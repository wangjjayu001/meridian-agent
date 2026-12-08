package com.cloudai.config;

import com.cloudai.service.VisitorMirrorService;
import lombok.RequiredArgsConstructor;
import org.apache.ibatis.executor.Executor;
import org.apache.ibatis.mapping.MappedStatement;
import org.apache.ibatis.mapping.SqlCommandType;
import org.apache.ibatis.plugin.Interceptor;
import org.apache.ibatis.plugin.Intercepts;
import org.apache.ibatis.plugin.Invocation;
import org.apache.ibatis.plugin.Plugin;
import org.apache.ibatis.plugin.Signature;
import org.springframework.stereotype.Component;

import java.util.Map;

@Component
@RequiredArgsConstructor
@Intercepts(@Signature(type = Executor.class, method = "update", args = {MappedStatement.class, Object.class}))
public class VisitorMirrorInterceptor implements Interceptor {
    private final VisitorMirrorService visitorMirrorService;

    @Override
    public Object intercept(Invocation invocation) throws Throwable {
        Object result = invocation.proceed();
        MappedStatement statement = (MappedStatement) invocation.getArgs()[0];
        if (statement.getSqlCommandType() == SqlCommandType.INSERT) {
            Object parameter = entityParameter(invocation.getArgs()[1]);
            visitorMirrorService.mirrorInsert(parameter);
        }
        return result;
    }

    @Override
    public Object plugin(Object target) {
        return Plugin.wrap(target, this);
    }

    private static Object entityParameter(Object parameter) {
        if (!(parameter instanceof Map<?, ?> values)) return parameter;
        for (String key : new String[]{"et", "param1", "record", "entity"}) {
            Object value = values.get(key);
            if (value != null) return value;
        }
        return parameter;
    }
}
