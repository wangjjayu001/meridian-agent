package com.cloudai.service;

import com.baomidou.mybatisplus.core.metadata.TableInfo;
import com.baomidou.mybatisplus.core.metadata.TableInfoHelper;
import com.cloudai.common.Json;
import com.cloudai.service.Storage;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.apache.ibatis.reflection.MetaObject;
import org.apache.ibatis.reflection.SystemMetaObject;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Service;
import org.springframework.beans.factory.annotation.Value;
import com.fasterxml.jackson.databind.JsonNode;

import java.sql.PreparedStatement;
import java.sql.Statement;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

/** Copies newly inserted space data into the isolated public visitor workspace. */
@Slf4j
@Service
@RequiredArgsConstructor
public class VisitorMirrorService {
    // A demo must never inherit a member's access to an actual inference or tool provider.
    private static final Set<String> SKIPPED_TABLES = Set.of("space", "space_member", "space_role",
            "model_provider", "model_def", "credential");
    @Value("${CLOUDAI_PRIVATE_SPACE_IDS:}")
    private String privateSpaceIds;
    private static final Set<String> VISITOR_OWNED_COLUMNS = Set.of(
            "owner_id", "created_by", "creator_id", "uploader_id", "author_id", "user_id");

    private final JdbcTemplate jdbc;
    private final Storage storage;

    public void mirrorInsert(Object entity) {
        if (entity == null) return;
        TableInfo tableInfo = TableInfoHelper.getTableInfo(entity.getClass());
        if (tableInfo == null || !"id".equals(tableInfo.getKeyProperty())) return;

        String table = tableInfo.getTableName();
        String idColumn = tableInfo.getKeyColumn();
        if (!safeIdentifier(table) || !safeIdentifier(idColumn) || SKIPPED_TABLES.contains(table)) return;

        MetaObject meta = SystemMetaObject.forObject(entity);
        Object recordId = meta.hasGetter(tableInfo.getKeyProperty()) ? meta.getValue(tableInfo.getKeyProperty()) : null;
        if (recordId == null) return;

        Map<String, Object> source = jdbc.queryForMap(
                "SELECT * FROM `" + table + "` WHERE `" + idColumn + "` = ?", recordId);
        String sourceSpaceId = string(source.get("space_id"));
        if (sourceSpaceId == null) sourceSpaceId = inferSourceSpace(table, source);
        if (sourceSpaceId == null) return;
        for (String id : privateSpaceIds.split(",")) {
            if (id.trim().equals(sourceSpaceId)) return;
        }

        String visitorSpaceId = jdbc.queryForObject("SELECT id FROM space WHERE type = 'visitor' LIMIT 1", String.class);
        if (visitorSpaceId == null || visitorSpaceId.equals(sourceSpaceId)) return;
        Long visitorUserId = jdbc.queryForObject("SELECT id FROM sys_user WHERE is_visitor = 1 LIMIT 1", Long.class);
        if (visitorUserId == null) return;

        Integer alreadyMirrored = jdbc.queryForObject("""
                SELECT COUNT(*) FROM visitor_mirror_map
                WHERE source_space_id = ? AND source_table = ? AND source_record_id = ?
                """, Integer.class, sourceSpaceId, table, String.valueOf(recordId));
        if (alreadyMirrored != null && alreadyMirrored > 0) return;

        Map<String, Object> copy = new LinkedHashMap<>(source);
        if (copy.containsKey("space_id")) copy.put("space_id", visitorSpaceId);
        for (String column : VISITOR_OWNED_COLUMNS) {
            if (copy.containsKey(column)) copy.put(column, visitorUserId);
        }
        for (Map.Entry<String, Object> column : new ArrayList<>(copy.entrySet())) {
            String parentTable = referenceTable(table, column.getKey());
            if (parentTable == null || column.getValue() == null) continue;
            String mappedId = mappedRecordId(sourceSpaceId, parentTable, column.getValue());
            if (mappedId != null) copy.put(column.getKey(), convertId(mappedId, column.getValue()));
        }

        boolean autoIncrement = isAutoIncrement(table, idColumn);
        if (autoIncrement) copy.remove(idColumn);
        else if (copy.get(idColumn) instanceof String) copy.put(idColumn, UUID.randomUUID().toString());

        remapStoragePaths(table, copy, sourceSpaceId, visitorSpaceId);
        if ("memory_doc".equals(table) && copy.containsKey("index_status")) copy.put("index_status", "pending");

        for (Map.Entry<String, Object> column : new ArrayList<>(copy.entrySet())) {
            if (column.getValue() instanceof String text && looksLikeJson(text)) {
                try {
                    copy.put(column.getKey(), Json.write(remapJson(Json.read(text), sourceSpaceId)));
                } catch (RuntimeException ignored) {
                    // Ordinary text may happen to start with a brace or bracket.
                }
            }
        }

        String sql = insertSql(table, copy.keySet());
        String mirroredId;
        try {
            if (autoIncrement) {
                KeyHolder keyHolder = new GeneratedKeyHolder();
                jdbc.update(connection -> {
                    PreparedStatement statement = connection.prepareStatement(sql, Statement.RETURN_GENERATED_KEYS);
                    bind(statement, copy.values().toArray());
                    return statement;
                }, keyHolder);
                mirroredId = String.valueOf(keyHolder.getKey());
            } else {
                jdbc.update(sql, copy.values().toArray());
                mirroredId = String.valueOf(copy.get(idColumn));
            }
            copyBackingData(table, source, copy, sourceSpaceId, visitorSpaceId);
        } catch (DuplicateKeyException e) {
            log.debug("Visitor copy skipped for duplicate {} record {} from space {}", table, recordId, sourceSpaceId);
            return;
        }

        jdbc.update("""
                INSERT INTO visitor_mirror_map (source_space_id, source_table, source_record_id, visitor_record_id)
                VALUES (?, ?, ?, ?)
                """, sourceSpaceId, table, String.valueOf(recordId), mirroredId);
        log.info("Copied new {} record {} into visitor space", table, recordId);
    }

    private String inferSourceSpace(String table, Map<String, Object> row) {
        String found = null;
        for (Map.Entry<String, Object> column : row.entrySet()) {
            String parentTable = referenceTable(table, column.getKey());
            if (parentTable == null || column.getValue() == null) continue;
            String parentSpace = jdbc.query("""
                    SELECT source_space_id FROM visitor_mirror_map
                    WHERE source_table = ? AND source_record_id = ? LIMIT 1
                    """, rs -> rs.next() ? rs.getString(1) : null, parentTable, String.valueOf(column.getValue()));
            if (parentSpace == null) continue;
            if (found != null && !found.equals(parentSpace)) return null;
            found = parentSpace;
        }
        return found;
    }

    private String mappedRecordId(String sourceSpaceId, String table, Object sourceId) {
        return jdbc.query("""
                SELECT visitor_record_id FROM visitor_mirror_map
                WHERE source_space_id = ? AND source_table = ? AND source_record_id = ? LIMIT 1
                """, rs -> rs.next() ? rs.getString(1) : null, sourceSpaceId, table, String.valueOf(sourceId));
    }

    private void remapStoragePaths(String table, Map<String, Object> copy, String sourceSpaceId, String visitorSpaceId) {
        String column = switch (table) {
            case "file_info" -> "storage_path";
            case "skill_version" -> "dir_path";
            default -> null;
        };
        if (column == null || !(copy.get(column) instanceof String path)) return;
        String prefix = table.equals("file_info") ? "files/" : "skills/";
        copy.put(column, path.replace(prefix + sourceSpaceId + "/", prefix + visitorSpaceId + "/"));
        String directoryColumn = table.equals("file_info") ? "dir_path" : null;
        if (directoryColumn != null && copy.get(directoryColumn) instanceof String directory) {
            copy.put(directoryColumn, directory.replace(prefix + sourceSpaceId + "/", prefix + visitorSpaceId + "/"));
        }
    }

    private void copyBackingData(String table, Map<String, Object> source, Map<String, Object> copy,
                                 String sourceSpaceId, String visitorSpaceId) {
        try {
            if ("file_info".equals(table)) {
                copyFile(string(source.get("storage_path")), string(copy.get("storage_path")));
            } else if ("skill_version".equals(table)) {
                copyDirectory(string(source.get("dir_path")), string(copy.get("dir_path")));
            } else if ("memory_doc".equals(table)) {
                String sourceStoreId = string(source.get("store_id"));
                String visitorStoreId = mappedRecordId(sourceSpaceId, "memory_store", sourceStoreId);
                String relativePath = string(source.get("path"));
                if (visitorStoreId != null && relativePath != null) {
                    Path from = Storage.within(storage.memoryDir(sourceSpaceId, sourceStoreId), relativePath);
                    Path to = Storage.within(storage.memoryDir(visitorSpaceId, visitorStoreId), relativePath);
                    copyFile(storage.rel(from), storage.rel(to));
                }
            }
        } catch (IOException e) {
            throw new IllegalStateException("Could not copy visitor file data", e);
        }
    }

    private void copyFile(String sourcePath, String visitorPath) throws IOException {
        if (sourcePath == null || visitorPath == null) return;
        Path from = storage.abs(sourcePath);
        if (!Files.isRegularFile(from)) return;
        Path to = storage.abs(visitorPath);
        Files.createDirectories(to.getParent());
        Files.copy(from, to, StandardCopyOption.REPLACE_EXISTING);
    }

    private void copyDirectory(String sourcePath, String visitorPath) throws IOException {
        if (sourcePath == null || visitorPath == null) return;
        Path from = storage.abs(sourcePath);
        if (!Files.isDirectory(from)) return;
        Path to = storage.abs(visitorPath);
        try (var paths = Files.walk(from)) {
            for (Path path : paths.toList()) {
                Path destination = to.resolve(from.relativize(path)).normalize();
                if (!destination.startsWith(to.normalize())) throw new IOException("Invalid copied directory path");
                if (Files.isDirectory(path)) Files.createDirectories(destination);
                else {
                    Files.createDirectories(destination.getParent());
                    Files.copy(path, destination, StandardCopyOption.REPLACE_EXISTING);
                }
            }
        }
    }

    private JsonNode remapJson(JsonNode node, String sourceSpaceId) {
        if (node == null) return null;
        if (node.isObject()) {
            var out = Json.obj();
            node.fields().forEachRemaining(field -> {
                String table = referenceTable(camelToSnake(field.getKey()));
                JsonNode value = field.getValue();
                if (table != null && value.isTextual()) {
                    String mapped = mappedRecordId(sourceSpaceId, table, value.asText());
                    out.set(field.getKey(), mapped == null ? value.deepCopy() : Json.M.getNodeFactory().textNode(mapped));
                } else {
                    out.set(field.getKey(), remapJson(value, sourceSpaceId));
                }
            });
            return out;
        }
        if (node.isArray()) {
            var out = Json.arr();
            node.forEach(value -> out.add(remapJson(value, sourceSpaceId)));
            return out;
        }
        return node.deepCopy();
    }

    private boolean isAutoIncrement(String table, String column) {
        String extra = jdbc.query("""
                SELECT EXTRA FROM information_schema.columns
                WHERE table_schema = DATABASE() AND table_name = ? AND column_name = ?
                """, rs -> rs.next() ? rs.getString(1) : "", table, column);
        return extra != null && extra.toLowerCase(Locale.ROOT).contains("auto_increment");
    }

    private static String insertSql(String table, Set<String> columns) {
        List<String> names = new ArrayList<>(columns);
        names.forEach(name -> { if (!safeIdentifier(name)) throw new IllegalArgumentException("Invalid column name"); });
        String sqlColumns = names.stream().map(name -> "`" + name + "`").reduce((a, b) -> a + ", " + b).orElseThrow();
        String values = String.join(", ", java.util.Collections.nCopies(names.size(), "?"));
        return "INSERT INTO `" + table + "` (" + sqlColumns + ") VALUES (" + values + ")";
    }

    private static void bind(PreparedStatement statement, Object[] values) throws java.sql.SQLException {
        for (int i = 0; i < values.length; i++) statement.setObject(i + 1, values[i]);
    }

    private static Object convertId(String mapped, Object original) {
        if (original instanceof Number) {
            try { return Long.valueOf(mapped); } catch (NumberFormatException ignored) { return original; }
        }
        return mapped;
    }

    private static String referenceTable(String table, String column) {
        if ("schedule_run".equals(table) && "task_id".equals(column)) return "schedule_task";
        return switch (column) {
            case "agent_id" -> "agent";
            case "session_id" -> "chat_session";
            case "provider_id" -> "model_provider";
            case "task_id" -> "team_task";
            case "team_id" -> "agent_team";
            case "team_session_id" -> "team_session";
            case "plugin_id" -> "tool_plugin";
            case "store_id" -> "memory_store";
            case "skill_id" -> "skill";
            case "credential_id" -> "credential";
            case "hook_id" -> "hook";
            case "channel_id" -> "message_channel";
            case "schedule_id" -> "schedule_task";
            case "agent_version_id" -> "agent_version";
            case "run_id" -> "agent_run";
            default -> null;
        };
    }

    private static String referenceTable(String column) {
        return referenceTable(null, column);
    }

    private static String camelToSnake(String value) {
        return value.replaceAll("([a-z0-9])([A-Z])", "$1_$2").toLowerCase(Locale.ROOT);
    }

    private static boolean looksLikeJson(String value) {
        String trimmed = value.stripLeading();
        return trimmed.startsWith("{") || trimmed.startsWith("[");
    }

    private static String string(Object value) {
        return value == null ? null : String.valueOf(value);
    }

    private static boolean safeIdentifier(String value) {
        return value != null && value.matches("[a-zA-Z0-9_]+");
    }
}
