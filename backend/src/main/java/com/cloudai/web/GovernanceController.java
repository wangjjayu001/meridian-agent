package com.cloudai.web;

import com.cloudai.auth.Perm;
import com.cloudai.auth.RequirePerm;
import com.cloudai.auth.UserContext;
import com.cloudai.common.BizException;
import com.cloudai.common.Json;
import com.cloudai.common.R;
import com.cloudai.service.ExecutorClient;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.web.bind.annotation.*;

import java.util.Arrays;

@RestController
@RequestMapping("/api/governance")
@RequiredArgsConstructor
@RequirePerm(Perm.AGENT_VIEW)
public class GovernanceController {
    private final ExecutorClient executor;

    @Value("${CLOUDAI_PRIVATE_SPACE_IDS:}")
    private String spaces;

    public record Review(@NotBlank @Size(max = 48) String code, @NotBlank String action,
                         int seq, @Size(max = 48) String reason, @Size(max = 240) String detail) {}

    private boolean available() {
        return !UserContext.isVisitor() && Arrays.stream(spaces.split(","))
                .map(String::trim).anyMatch(UserContext.spaceId()::equals);
    }

    @GetMapping("/available")
    public R<Boolean> enabled() {
        return R.ok(available());
    }

    @PostMapping
    public R<JsonNode> review(@Valid @RequestBody Review request) {
        if (!available()) throw BizException.forbidden();
        if (!"get".equals(request.action())) UserContext.require(Perm.AGENT_EDIT);
        ObjectNode payload = Json.obj().put("space", UserContext.spaceId())
                .put("principal", UserContext.userId()).put("code", request.code())
                .put("action", request.action()).put("seq", request.seq())
                .put("reason", request.reason() == null ? "" : request.reason())
                .put("detail", request.detail() == null ? "" : request.detail());
        return R.ok(executor.call("POST", "/governance", payload, 20));
    }
}
