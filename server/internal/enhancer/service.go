package enhancer

import (
	"context"
	"strings"
	"time"

	"promptenhancer/internal/model"
	"promptenhancer/internal/provider"
)

const (
	streamBudget   = 85 * time.Second
	completeBudget = 60 * time.Second
	formatNotice   = "输出未完全符合六要素格式"
)

// ModelLookup 由 service.ModelService 实现；enhancer 不直接碰文件仓储。
type ModelLookup interface {
	ResolveForUse(uid, id string) (model.ModelConfig, error)
}

// SessionWriter 由 service.SessionService 背后的仓储实现。
type SessionWriter interface {
	Save(uid string, session model.Session) error
}

// SceneResolver 由 service.SceneService 实现：动态解析场景/任务组合。
type SceneResolver interface {
	Resolve(uid, sceneKey, taskType string) (model.ScenePrompt, error)
}

// Event 是增强服务给 HTTP 层的唯一流式输出形态。
type Event struct {
	Type    string
	Text    string
	Result  *model.EnhanceResult
	Code    int
	Message string
}

// Service 编排提示词组装、Provider 调用与会话落盘。
type Service struct {
	models   ModelLookup
	registry *provider.Registry
	sessions SessionWriter
	scenes   SceneResolver
}

func NewService(models ModelLookup, registry *provider.Registry, sessions SessionWriter, scenes SceneResolver) *Service {
	return &Service{models: models, registry: registry, sessions: sessions, scenes: scenes}
}

// Enhance 执行非流式增强；用户付费调用零自动重试。
func (s *Service) Enhance(parent context.Context, uid string, in model.EnhanceRequest) (model.EnhanceResult, string, error) {
	m, sys, user, p, err := s.prepare(uid, in)
	if err != nil {
		return model.EnhanceResult{}, "", err
	}
	ctx, cancel := context.WithTimeout(parent, budgetFor(m.TimeoutMS, completeBudget))
	defer cancel()
	text, usage, err := p.Complete(ctx, m, sys, user)
	if err != nil {
		return model.EnhanceResult{}, "", normalizeProviderError(err)
	}
	return s.finish(uid, in, m.ModelName, text, usage)
}

// Stream 返回归一化事件流；会话仅在收到上游结束标记后落盘。
func (s *Service) Stream(parent context.Context, uid string, in model.EnhanceRequest) (<-chan Event, error) {
	m, sys, user, p, err := s.prepare(uid, in)
	if err != nil {
		return nil, err
	}
	ctx, cancel := context.WithTimeout(parent, budgetFor(m.TimeoutMS, streamBudget))
	usage := &model.Usage{}
	chunks, err := p.Stream(provider.WithUsageSink(ctx, usage), m, sys, user)
	if err != nil {
		cancel()
		return nil, normalizeProviderError(err)
	}
	out := make(chan Event, 16)
	go func() {
		defer close(out)
		defer cancel()
		var builder strings.Builder
		for chunk := range chunks {
			if chunk.Err != nil {
				send(ctx, out, Event{Type: "error", Code: provider.CodeFor(chunk.Err), Message: chunk.Err.Message})
				return
			}
			if chunk.Done {
				result, note, finishErr := s.finish(uid, in, m.ModelName, builder.String(), *usage)
				if finishErr != nil {
					send(ctx, out, Event{Type: "error", Code: model.CodeInternal, Message: "会话保存失败"})
					return
				}
				send(ctx, out, Event{Type: "done", Result: &result, Message: note})
				return
			}
			if chunk.Delta == "" {
				continue
			}
			builder.WriteString(chunk.Delta)
			if !send(ctx, out, Event{Type: "delta", Text: chunk.Delta}) {
				return
			}
		}
		send(ctx, out, Event{Type: "error", Code: model.CodeInvalidResp, Message: "上游响应格式非法"})
	}()
	return out, nil
}

func (s *Service) prepare(uid string, in model.EnhanceRequest) (model.ModelConfig, string, string, provider.Provider, error) {
	scene, err := ValidateRequest(in, s.scenes, uid)
	if err != nil {
		return model.ModelConfig{}, "", "", nil, err
	}
	in = normalize(in)
	if strings.TrimSpace(in.ModelID) == "" {
		return model.ModelConfig{}, "", "", nil, model.NewError(model.CodeNoModel, "未选择模型")
	}
	m, err := s.models.ResolveForUse(uid, in.ModelID)
	if err != nil {
		return model.ModelConfig{}, "", "", nil, err
	}
	p, err := s.registry.Get(m.Protocol)
	if err != nil {
		return model.ModelConfig{}, "", "", nil, model.NewError(model.CodeInvalidResp, "不支持的模型协议")
	}
	sys, user, err := BuildPrompt(in, scene)
	return m, sys, user, p, err
}

func (s *Service) finish(uid string, in model.EnhanceRequest, modelName, text string, usage model.Usage) (model.EnhanceResult, string, error) {
	in = normalize(in)
	id, err := model.NewID()
	if err != nil {
		return model.EnhanceResult{}, "", err
	}
	created := time.Now().Format(time.RFC3339)
	elements, complete := ParseElements(text)
	if model.IsPlainOutputTask(in.TaskType) {
		// 独立提示词任务输出改写后的提示词正文，不套六要素：跳过解析，也不报「格式不符」。
		elements, complete = model.Elements{}, true
	}
	session := model.Session{
		ID: id, UID: uid, Scene: in.Scene, TaskType: in.TaskType, ModelID: in.ModelID,
		ModelName: modelName, Input: in.Input, Enhanced: text, Elements: elements,
		Usage: usage, CreatedAt: created,
	}
	if err = s.sessions.Save(uid, session); err != nil {
		return model.EnhanceResult{}, "", err
	}
	result := model.EnhanceResult{ID: id, Enhanced: text, Elements: elements, Usage: usage, CreatedAt: created}
	note := ""
	if !complete {
		note = formatNotice
	}
	return result, note, nil
}

// budgetFor 取用户 timeout_ms 与全局预算中的较小值；外层 handler 90s 始终更长。
func budgetFor(timeoutMS int, cap time.Duration) time.Duration {
	if timeoutMS > 0 {
		custom := time.Duration(timeoutMS) * time.Millisecond
		if custom < cap {
			return custom
		}
	}
	return cap
}

func normalizeProviderError(err error) error {
	pe := provider.AsProviderError(err)
	return model.NewError(provider.CodeFor(err), pe.Message)
}

func send(ctx context.Context, out chan<- Event, event Event) bool {
	select {
	case out <- event:
		return true
	case <-ctx.Done():
		return false
	}
}

// SessionSaver 适配只暴露 Save 的仓储给 SessionWriter 使用。
type SessionSaver = SessionWriter
