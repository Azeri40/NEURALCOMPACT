package com.compactai.research.config;

import javax.sql.DataSource;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.convert.converter.Converter;
import org.springframework.format.FormatterRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

import com.compactai.common.persistence.SqliteDataSourceFactory;
import com.compactai.research.fizi.ChatMlOllama;
import com.compactai.research.fizi.ConversationStore;
import com.compactai.research.fizi.FiziService;
import com.compactai.research.fizi.FiziTools;
import com.compactai.research.fizi.LlmClient;
import com.compactai.research.integration.AgentAdapter;
import com.compactai.research.knowledge.KnowledgeStore;
import com.compactai.research.model.RunStatus;
import com.compactai.research.service.ComparisonService;
import com.compactai.research.service.MetricsService;
import com.compactai.research.service.RunService;
import com.compactai.research.service.TemplateService;
import com.fasterxml.jackson.databind.ObjectMapper;

@Configuration
public class FiziConfig implements WebMvcConfigurer {

    @Bean(destroyMethod = "close")
    DataSource fiziDataSource(ResearchProperties p) {
        return SqliteDataSourceFactory.create(p.dataDir().resolve("fizi.db"), "fizi-db");
    }

    @Bean
    ConversationStore conversationStore(DataSource dataSource, ObjectMapper mapper, ResearchProperties p) {
        return new ConversationStore(dataSource, mapper, p.fizi().maxConversations());
    }

    @Bean
    KnowledgeStore knowledgeStore(ResearchProperties p, ObjectMapper mapper) {
        return new KnowledgeStore(p.dataDir().resolve("knowledge.db"), mapper);
    }

    @Bean
    FiziTools fiziTools(RunService runs, MetricsService metrics, TemplateService templates, ComparisonService comparison, KnowledgeStore knowledge) {
        return new FiziTools(runs, metrics, templates, comparison, knowledge);
    }

    @Bean
    FiziService fiziService(ResearchProperties p, AgentAdapter agent, FiziTools tools, ConversationStore store, ObjectMapper mapper,
                            KnowledgeStore knowledge) {
        ResearchProperties.Fizi f = p.fizi();
        LlmClient llm = switch (f.provider()) {
            case "ollama" -> "chatml".equals(f.promptFormat())
                    ? new ChatMlOllama(f.ollamaUrl(), f.model(), f.timeout(), f.numCtx(), f.keepAlive(), f.maxTokens(), f.thinkingBudget(), mapper)
                    : new LlmClient.Ollama(f.ollamaUrl(), f.model(), f.timeout(), mapper);
            case "openai" -> new LlmClient.OpenAiCompatible(f.openaiBaseUrl(), f.openaiApiKey(), f.model(), f.timeout(), mapper);
            default -> null;
        };
        return new FiziService(f, llm, agent, tools, store, knowledge);
    }

    /** Loads the model and caches Fizi's static prompt in the background, so the first question starts warm. */
    @Bean
    org.springframework.boot.ApplicationRunner fiziWarmUp(FiziService fizi, ResearchProperties p) {
        return args -> {
            if ("ollama".equals(p.fizi().provider()) && !Boolean.getBoolean("compactai.fizi.skipWarmUp")) {
                Thread.ofVirtual().name("fizi-warmup").start(fizi::warmUp);
            }
        };
    }

    /** Query parameters such as {@code ?status=completed} use the API's lowercase vocabulary. */
    @Override
    public void addFormatters(FormatterRegistry registry) {
        registry.addConverter(new Converter<String, RunStatus>() {
            @Override
            public RunStatus convert(String source) {
                return source.isEmpty() ? null : RunStatus.fromValue(source);
            }
        });
    }
}
