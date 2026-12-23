package generator

import (
	"context"
	"strings"
	"time"
	"unicode/utf8"

	"promptenhancer/internal/model"
	"promptenhancer/internal/provider"
)

const (
	generateBudget  = 60 * time.Second
	maxDescription  = 2000
	noModelMessage  = "未选择模型"
	invalidResponse = "生成结果不符合要求"
)

// ModelLookup 由 service.ModelService 实现；generator 不直接碰文件仓储。
type ModelLookup interface {
	ResolveForUse(uid, id string) (model.ModelConfig, error)
}

// Service 编排两个 AI 生成动作。与 enhancer 不同，它不写会话、不解析六要素。
type Service struct {
	models   ModelLookup
	registry *provider.Registry
}

func NewService(models ModelLookup, registry *provider.Registry) *Service {
	return &Service{models: models, registry: registry}
}

// GenerateScene 生成场景/任务组合；付费调用零自动重试，失败由用户手动重试。
func (s *Service) GenerateScene(parent context.Context, uid string, in model.GenerateSceneRequest) (model.SceneGeneration, error) {
	var out model.SceneGeneration
	if err := validateDescription(in.Description); err != nil {
		return out, err
	}
	m, p, err := s.resolve(uid, in.ModelID)
	if err != nil {
		return out, err
	}
	ctx, cancel := context.WithTimeout(parent, budgetFor(m.TimeoutMS))
	defer cancel()
	text, _, err := p.Complete(ctx, m, sceneSystemPrompt, sceneUserPrompt(in.Description))
	if err != nil {
		return out, normalizeProviderError(err)
	}
	out, err = parseSceneGeneration(text)
	if err != nil {
		return out, err
	}
	// AI 生成场景模板一律配置内置 Rules，不依赖模型输出或外部规则。
	out.Rules = model.BuiltinRulesFor(out.TaskType)
	return out, nil
}

// GenerateRules 生成工作规则纯文本；输出原样返回，服务端不改写、不加标题、不套模板。
func (s *Service) GenerateRules(parent context.Context, uid string, in model.GenerateRulesRequest) (model.RulesGeneration, error) {
	var out model.RulesGeneration
	if err := validateDescription(in.Description); err != nil {
		return out, err
	}
	m, p, err := s.resolve(uid, in.ModelID)
	if err != nil {
		return out, err
	}
	ctx, cancel := context.WithTimeout(parent, budgetFor(m.TimeoutMS))
	defer cancel()
	text, _, err := p.Complete(ctx, m, rulesSystemPrompt, rulesUserPrompt(in))
	if err != nil {
		return out, normalizeProviderError(err)
	}
	if strings.TrimSpace(text) == "" {
		return out, invalidGeneration()
	}
	out.Rules = text
	return out, nil
}

// resolve 校验 model_id 并解析模型与协议；上游错误码由 ResolveForUse 原样带回。
func (s *Service) resolve(uid, modelID string) (model.ModelConfig, provider.Provider, error) {
	if strings.TrimSpace(modelID) == "" {
		return model.ModelConfig{}, nil, model.NewError(model.CodeNoModel, noModelMessage)
	}
	m, err := s.models.ResolveForUse(uid, modelID)
	if err != nil {
		return model.ModelConfig{}, nil, err
	}
	p, err := s.registry.Get(m.Protocol)
	if err != nil {
		return model.ModelConfig{}, nil, model.NewError(model.CodeInvalidResp, "不支持的模型协议")
	}
	return m, p, nil
}

func validateDescription(desc string) error {
	n := utf8.RuneCountInString(desc)
	if n < 1 || n > maxDescription {
		return model.NewError(model.CodeBadRequest, "description 长度必须在 1-2000 字符之间")
	}
	return nil
}

// budgetFor 取用户 timeout_ms 与全局预算的较小值；外层 handler 上下文始终更长。
func budgetFor(timeoutMS int) time.Duration {
	if timeoutMS > 0 {
		custom := time.Duration(timeoutMS) * time.Millisecond
		if custom < generateBudget {
			return custom
		}
	}
	return generateBudget
}

// normalizeProviderError 把 Provider 错误归一化为业务错误，不吞成 42209。
func normalizeProviderError(err error) error {
	pe := provider.AsProviderError(err)
	return model.NewError(provider.CodeFor(err), pe.Message)
}
