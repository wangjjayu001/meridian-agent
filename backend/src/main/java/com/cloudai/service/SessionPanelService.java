package com.cloudai.service;

import com.cloudai.auth.Perm;
import com.cloudai.auth.UserContext;
import com.cloudai.common.BizException;
import com.cloudai.common.Json;
import com.cloudai.entity.ChatSession;
import com.cloudai.mapper.Mappers.AgentMapper;
import com.cloudai.mapper.Mappers.MemoryStoreMapper;
import com.fasterxml.jackson.databind.JsonNode;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.io.IOException;
import java.nio.file.Files;
import java.util.Map;
import java.util.Objects;

/** Only a server-side binding can expose an interactive provider to a private web session. */
@Slf4j
@Service
@RequiredArgsConstructor
public class SessionPanelService {
    private final Storage storage;
    private final AgentMapper agents;
    private final MemoryStoreMapper stores;
    private final ExecutorClient executor;

    public record Request(@NotNull @Size(max = 80) String item,
                          @NotBlank @Pattern(regexp = "[a-zA-Z0-9_-]{1,48}") String action,
                          @NotNull @Min(0) Integer revision,
                          @NotNull @Size(max = 12) Map<@Pattern(regexp = "[a-zA-Z0-9_-]{1,40}") String,
                                  @NotNull @Size(max = 240) String> values) {}

    public boolean enabled(ChatSession session) {
        if (UserContext.get() == null || UserContext.isVisitor()
                || !UserContext.has(Perm.AGENT_VIEW) || !UserContext.has(Perm.SESSION_USE)
                || !"web".equals(session.getSource())
                || !Objects.equals(session.getCreatorId(), UserContext.userId())
                || !Objects.equals(session.getSpaceId(), UserContext.spaceId())) return false;

        var file = storage.root().resolve("providers/panels.json");
        if (!Files.isRegularFile(file)) return false;
        try {
            var binding = Json.M.readTree(file.toFile()).path(session.getSpaceId()).path(session.getAgentId());
            if (!binding.isObject() || !Objects.equals(session.getAgentVersion(), binding.path("version").asInt(-1))) {
                return false;
            }
            var agent = agents.selectById(session.getAgentId());
            if (agent == null || !"available".equals(agent.getStatus())
                    || !session.getSpaceId().equals(agent.getSpaceId())
                    || !Objects.equals(session.getAgentVersion(), agent.getVersion())) return false;
            String storeId = binding.path("store").asText("");
            if (storeId.isBlank()) return true;
            var store = stores.selectById(storeId);
            if (store == null || !"active".equals(store.getStatus())
                    || !session.getSpaceId().equals(store.getSpaceId())
                    || !MemoryService.visible(store, UserContext.userId())) return false;
            var config = agent.getConfig();
            if (config == null || !config.path("memoryEnabled").asBoolean()) return false;
            for (var link : config.path("memoryStores")) {
                if (storeId.equals(link.path("storeId").asText()) && "ro".equals(link.path("access").asText())) {
                    return true;
                }
            }
        } catch (IOException e) {
            log.warn("Cannot read session panel bindings");
        }
        return false;
    }

    public JsonNode interact(ChatSession session, Request request) {
        if (!enabled(session)) throw BizException.forbidden();
        boolean canAct = UserContext.has(Perm.AGENT_EDIT);
        if (!"get".equals(request.action()) && !canAct) throw BizException.forbidden();
        var payload = Json.obj().put("space", session.getSpaceId()).put("principal", UserContext.userId())
                .put("session", session.getId()).put("agent", session.getAgentId())
                .put("version", session.getAgentVersion()).put("canAct", canAct)
                .put("action", request.action()).put("item", request.item()).put("revision", request.revision());
        payload.set("values", Json.M.valueToTree(request.values()));
        return executor.call("POST", "/session/panel", payload, 20);
    }
}
