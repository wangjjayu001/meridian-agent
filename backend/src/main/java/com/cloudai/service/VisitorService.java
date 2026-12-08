package com.cloudai.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.cloudai.auth.TokenService;
import com.cloudai.common.BizException;
import com.cloudai.common.Json;
import com.cloudai.entity.Space;
import com.cloudai.entity.SpaceMember;
import com.cloudai.entity.User;
import com.cloudai.mapper.CoreMappers.SpaceMapper;
import com.cloudai.mapper.CoreMappers.SpaceMemberMapper;
import com.cloudai.mapper.CoreMappers.UserMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.core.annotation.Order;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.security.SecureRandom;
import java.time.LocalDateTime;
import java.util.Base64;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@Service
@Order(2)
@RequiredArgsConstructor
public class VisitorService implements ApplicationRunner {
    private static final String VISITOR_USERNAME = "meridian_visitor";
    private static final String VISITOR_EMAIL = "meridian-visitor@example.invalid";

    private final UserMapper userMapper;
    private final SpaceMapper spaceMapper;
    private final SpaceMemberMapper memberMapper;
    private final JdbcTemplate jdbc;
    private final TokenService tokenService;
    private final BCryptPasswordEncoder encoder = new BCryptPasswordEncoder();
    private final SecureRandom random = new SecureRandom();

    @Override
    @Transactional
    public void run(ApplicationArguments args) {
        ensureVisitorColumn();
        User visitor = userMapper.selectOne(new LambdaQueryWrapper<User>().eq(User::getUsername, VISITOR_USERNAME));
        if (visitor == null) {
            visitor = new User();
            visitor.setUsername(VISITOR_USERNAME);
            visitor.setEmail(VISITOR_EMAIL);
            visitor.setDisplayName("演示访客");
            visitor.setPasswordHash(encoder.encode(randomPassword()));
            visitor.setIsAdmin(false);
            visitor.setIsVisitor(true);
            visitor.setStatus("active");
            userMapper.insert(visitor);
        } else if (!Boolean.TRUE.equals(visitor.getIsVisitor())) {
            visitor.setIsVisitor(true);
            userMapper.updateById(visitor);
        }

        Space space = spaceMapper.selectOne(new LambdaQueryWrapper<Space>().eq(Space::getType, "visitor").last("limit 1"));
        if (space == null) {
            space = new Space();
            space.setId(Json.uuid());
            space.setName("访客空间");
            space.setDescription("访客可在此体验和编辑演示数据");
            space.setType("visitor");
            space.setCustomEnvEnabled(false);
            space.setOwnerId(visitor.getId());
            spaceMapper.insert(space);
        }
        ensureMembership(space.getId(), visitor.getId(), "visitor");

        String visitorSpaceId = space.getId();
        List<Long> adminIds = jdbc.query("SELECT id FROM sys_user WHERE is_admin = 1 AND status = 'active'",
                (rs, rowNum) -> rs.getLong("id"));
        for (Long adminId : adminIds) ensureMembership(visitorSpaceId, adminId, "owner");
    }

    public Map<String, Object> login() {
        User visitor = userMapper.selectOne(new LambdaQueryWrapper<User>().eq(User::getUsername, VISITOR_USERNAME));
        if (visitor == null || !Boolean.TRUE.equals(visitor.getIsVisitor())) {
            throw new BizException(503, "访客空间尚未初始化");
        }
        BizException.check("active".equals(visitor.getStatus()), "访客体验暂不可用");
        visitor.setLastLoginAt(LocalDateTime.now());
        userMapper.updateById(visitor);
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("token", tokenService.issue(visitor.getId()));
        result.put("user", visitor);
        return result;
    }

    public void ensureAdministratorAccess(long userId) {
        Space space = spaceMapper.selectOne(new LambdaQueryWrapper<Space>().eq(Space::getType, "visitor").last("limit 1"));
        if (space != null) ensureMembership(space.getId(), userId, "owner");
    }

    private void ensureVisitorColumn() {
        Integer columns = jdbc.queryForObject("""
                SELECT COUNT(*) FROM information_schema.columns
                WHERE table_schema = DATABASE() AND table_name = 'sys_user' AND column_name = 'is_visitor'
                """, Integer.class);
        if (columns == null || columns == 0) {
            jdbc.execute("ALTER TABLE sys_user ADD COLUMN is_visitor TINYINT(1) NOT NULL DEFAULT 0 COMMENT '受限访客演示账号' AFTER is_admin");
        }
        jdbc.execute("""
                CREATE TABLE IF NOT EXISTS visitor_mirror_map (
                  source_space_id VARCHAR(36) NOT NULL,
                  source_table VARCHAR(64) NOT NULL,
                  source_record_id VARCHAR(128) NOT NULL,
                  visitor_record_id VARCHAR(128) NOT NULL,
                  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
                  PRIMARY KEY (source_space_id, source_table, source_record_id)
                ) COMMENT '访客空间数据副本映射'
                """);
    }

    private void ensureMembership(String spaceId, long userId, String roleCode) {
        SpaceMember member = memberMapper.selectOne(new LambdaQueryWrapper<SpaceMember>()
                .eq(SpaceMember::getSpaceId, spaceId).eq(SpaceMember::getUserId, userId));
        if (member == null) {
            member = new SpaceMember();
            member.setSpaceId(spaceId);
            member.setUserId(userId);
            member.setRoleCode(roleCode);
            memberMapper.insert(member);
        } else if (!roleCode.equals(member.getRoleCode())) {
            member.setRoleCode(roleCode);
            memberMapper.updateById(member);
        }
    }

    private String randomPassword() {
        byte[] bytes = new byte[32];
        random.nextBytes(bytes);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
    }
}
