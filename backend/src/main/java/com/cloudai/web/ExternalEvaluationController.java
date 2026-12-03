
package com.cloudai.web;

import com.cloudai.common.BizException;
import com.cloudai.common.R;
import com.cloudai.service.ExternalEvaluationService;
import com.fasterxml.jackson.databind.JsonNode;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.web.bind.annotation.*;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Map;

@RestController
@RequestMapping("/api/internal/ontodataworks/v1")
@RequiredArgsConstructor
public class ExternalEvaluationController {
    private final ExternalEvaluationService evaluation;

    @Value("${cloudai.ontodataworks.token:}")
    private String integrationToken;
    @Value("${cloudai.ontodataworks.space:}")
    private String modelSpace;

    private void authorize(String supplied) {
        if (integrationToken.length() < 32 || modelSpace.isBlank() || supplied == null ||
                !MessageDigest.isEqual(integrationToken.getBytes(StandardCharsets.UTF_8),
                                       supplied.getBytes(StandardCharsets.UTF_8))) {
            throw BizException.forbidden();
        }
    }

    @GetMapping("/capabilities")
    public R<Map<String, Object>> capabilities(@RequestHeader(value = "X-OntoDataWorks-Token", required = false) String token) {
        authorize(token);
        return R.ok(Map.of("protocol", "ontodataworks-meridian/1.0", "external_case", true,
                "judge_available", evaluation.judgeAvailable(modelSpace)));
    }

    @PutMapping("/cases/{id}")
    public R<JsonNode> register(@RequestHeader("X-OntoDataWorks-Token") String token,
                                @PathVariable String id, @RequestBody JsonNode body) {
        authorize(token);
        return R.ok(evaluation.register(modelSpace, id, body));
    }

    @GetMapping("/cases/{id}")
    public R<JsonNode> load(@RequestHeader("X-OntoDataWorks-Token") String token, @PathVariable String id) {
        authorize(token);
        return R.ok(evaluation.load(modelSpace, id));
    }

    @PutMapping("/cases/{id}/attempts/{attempt}")
    public R<JsonNode> score(@RequestHeader("X-OntoDataWorks-Token") String token, @PathVariable String id,
                            @PathVariable String attempt, @RequestBody JsonNode body) {
        authorize(token);
        return R.ok(evaluation.enqueue(modelSpace, id, attempt, body));
    }

    @PutMapping("/cases/{id}/annotations/{revision}")
    public R<JsonNode> annotate(@RequestHeader("X-OntoDataWorks-Token") String token, @PathVariable String id,
                               @PathVariable String revision, @RequestBody JsonNode body) {
        authorize(token);
        return R.ok(evaluation.annotate(modelSpace, id, revision, body));
    }
}
