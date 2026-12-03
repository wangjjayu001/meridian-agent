
package com.cloudai.service;

import com.cloudai.common.BizException;
import com.cloudai.common.Json;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import jakarta.annotation.PreDestroy;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.annotation.Isolation;

import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

/** Meridian owns external attempts and append-only annotations without creating ChatSession rows. */
@Service
@Slf4j
@RequiredArgsConstructor
public class ExternalEvaluationService {
    private final JdbcTemplate jdbc;
    private final EvalService judge;
    private final ModelService models;
    private final AtomicBoolean processing = new AtomicBoolean();
    private final ExecutorService scorer = Executors.newSingleThreadExecutor(task -> {
        Thread thread = new Thread(task, "external-evaluation");
        thread.setDaemon(true);
        return thread;
    });
    @Value("${cloudai.ontodataworks.space:}")
    private String modelSpace;

    private static String required(JsonNode body, String field, int max) {
        JsonNode value = body.path(field);
        if (!value.isTextual() || value.textValue().isBlank() || value.textValue().length() > max)
            throw new BizException(422, "无效字段：" + field);
        return value.textValue();
    }

    private static void key(String value) {
        if (!value.matches("[a-f0-9]{64}")) throw new BizException(422, "外部标识无效");
    }

    private static JsonNode parse(String value) {
        try { return Json.M.readTree(value); }
        catch (Exception error) { throw new IllegalStateException("Invalid stored evaluation JSON", error); }
    }

    public boolean judgeAvailable(String space) {
        try {
            String ref = models.defaultRef(space);
            return ref != null && models.resolve(space, ref) != null;
        } catch (BizException error) {
            return false;
        }
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public JsonNode register(String space, String id, JsonNode body) {
        key(id);
        required(body, "source_run_id", 80);
        required(body, "actor", 80);
        jdbc.update("INSERT INTO external_eval_case(space_id, case_id, context) VALUES (?,?,?) ON DUPLICATE KEY UPDATE case_id=case_id",
                space, id, body.toString());
        JsonNode saved = load(space, id);
        if (!saved.path("context").equals(body)) throw new BizException(409, "外部案例内容冲突");
        return saved;
    }

    public JsonNode load(String space, String id) {
        key(id);
        List<String> cases = jdbc.query("SELECT context FROM external_eval_case WHERE space_id=? AND case_id=?",
                (rs, n) -> rs.getString(1), space, id);
        if (cases.isEmpty()) throw new BizException(404, "评测案例不存在");
        ObjectNode result = Json.obj().put("id", id);
        result.set("context", parse(cases.get(0)));
        ArrayNode attempts = result.putArray("attempts");
        jdbc.query("SELECT attempt_id, status, judge_model, payload, result FROM external_eval_attempt WHERE space_id=? AND case_id=? ORDER BY sequence_no DESC LIMIT 100",
                rs -> {
                    ObjectNode entry = attempts.addObject().put("id", rs.getString(1)).put("state", rs.getString(2));
                    entry.put("judge_model", rs.getString(3));
                    JsonNode payload = parse(rs.getString(4));
                    entry.put("replay_run_id", payload.path("replay_run_id").asText());
                    entry.set("checks", payload.path("checks"));
                    if (rs.getString(5) != null) entry.set("result", parse(rs.getString(5)));
                }, space, id);
        ArrayNode annotations = result.putArray("annotations");
        jdbc.query("SELECT revision_id, payload, created_at FROM external_eval_annotation WHERE space_id=? AND case_id=? ORDER BY sequence_no DESC LIMIT 100",
                rs -> {
                    ObjectNode entry = annotations.addObject().put("id", rs.getString(1)).put("created_at", rs.getTimestamp(3).toInstant().toString());
                    entry.set("annotation", parse(rs.getString(2)));
                }, space, id);
        return result;
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public JsonNode enqueue(String space, String id, String attempt, JsonNode body) {
        key(attempt);
        load(space, id);
        required(body, "replay_run_id", 80);
        required(body, "judge_input", 24000);
        List<String> old = jdbc.query("SELECT payload FROM external_eval_attempt WHERE space_id=? AND case_id=? AND attempt_id=?",
                (rs, n) -> rs.getString(1), space, id, attempt);
        if (!old.isEmpty()) {
            if (!parse(old.get(0)).equals(body)) throw new BizException(409, "评测批次内容冲突");
            return load(space, id);
        }
        String modelRef = models.defaultRef(space);
        if (modelRef == null) throw new BizException(422, "请配置 Meridian 裁判模型");
        models.resolve(space, modelRef);
        jdbc.update("""
                INSERT INTO external_eval_attempt(space_id,case_id,attempt_id,status,judge_model,payload)
                VALUES (?,?,?,'QUEUED',?,?) ON DUPLICATE KEY UPDATE attempt_id=attempt_id
                """, space, id, attempt, modelRef, body.toString());
        String saved = jdbc.queryForObject("""
                SELECT payload FROM external_eval_attempt WHERE space_id=? AND case_id=? AND attempt_id=? FOR UPDATE
                """, String.class, space, id, attempt);
        if (!parse(saved).equals(body)) throw new BizException(409, "评测批次内容冲突");
        return load(space, id);
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public JsonNode annotate(String space, String id, String revision, JsonNode body) {
        key(revision);
        load(space, id);
        required(body, "actor", 80);
        String label = required(body, "label", 30);
        if (!List.of("correct", "incorrect", "undetermined").contains(label))
            throw new BizException(422, "标注结论无效");
        required(body, "reason", 2000);
        if (body.toString().length() > 8000) throw new BizException(422, "标注内容超限");
        jdbc.update("""
                INSERT INTO external_eval_annotation(space_id,case_id,revision_id,payload)
                VALUES (?,?,?,?) ON DUPLICATE KEY UPDATE revision_id=revision_id
                """, space, id, revision, body.toString());
        String existing = jdbc.queryForObject(
                "SELECT payload FROM external_eval_annotation WHERE space_id=? AND case_id=? AND revision_id=?",
                String.class, space, id, revision);
        if (!parse(existing).equals(body)) throw new BizException(409, "标注版本内容冲突");
        return load(space, id);
    }

    @Scheduled(fixedDelay = 2000)
    public void scheduleAttempt() {
        if (modelSpace.isBlank() || !processing.compareAndSet(false, true)) return;
        scorer.submit(() -> {
            try {
                processAttempt();
            } catch (RuntimeException error) {
                log.warn("External evaluation worker failed: {}", error.getClass().getSimpleName());
            } finally {
                processing.set(false);
            }
        });
    }

    @PreDestroy
    void close() {
        scorer.shutdownNow();
    }

    private void processAttempt() {
        jdbc.update("""
                UPDATE external_eval_attempt SET status='INTERRUPTED'
                WHERE space_id=? AND status='RUNNING' AND started_at < CURRENT_TIMESTAMP - INTERVAL 15 MINUTE
                """, modelSpace);
        List<Map<String, Object>> pending = jdbc.queryForList("""
                SELECT sequence_no, judge_model, payload FROM external_eval_attempt
                WHERE space_id=? AND status='QUEUED' ORDER BY sequence_no LIMIT 1
                """, modelSpace);
        if (pending.isEmpty()) return;
        Map<String, Object> item = pending.get(0);
        Object sequence = item.get("sequence_no");
        if (jdbc.update("""
                UPDATE external_eval_attempt SET status='RUNNING', started_at=CURRENT_TIMESTAMP
                WHERE sequence_no=? AND status='QUEUED'
                """, sequence) != 1) return;
        try {
            JsonNode payload = parse((String) item.get("payload"));
            JsonNode result = judge.judgeExternal(modelSpace, (String)item.get("judge_model"), payload.path("judge_input").asText());
            finish(sequence, "SUCCEEDED", result);
        } catch (RuntimeException error) {
            finish(sequence, "FAILED", Json.obj().put("message", "Meridian 裁判调用失败，请检查模型配置后创建新的评测批次"));
        }
    }

    private void finish(Object sequence, String status, JsonNode result) {
        jdbc.update("UPDATE external_eval_attempt SET status=?,result=? WHERE sequence_no=? AND status='RUNNING'",
                status, result.toString(), sequence);
    }
}
