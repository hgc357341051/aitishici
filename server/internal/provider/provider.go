// Package provider 定义唯一的 Provider 公共契约与错误归一化。
package provider

import (
	"context"
	"errors"
	"sync"

	"promptenhancer/internal/model"
)

// Provider 是 SIGNED 接口，签名不得改动。
type Provider interface {
	Protocol() string
	TestConnection(ctx context.Context, m model.ModelConfig) model.TestResult
	Stream(ctx context.Context, m model.ModelConfig, sys, user string) (<-chan Chunk, error)
	Complete(ctx context.Context, m model.ModelConfig, sys, user string) (string, model.Usage, error)
}

// ModelLister 是可选能力接口：支持列出上游可用模型的 Provider 额外实现。
// Registry 用类型断言探测，不改动 SIGNED 的 Provider 接口。
type ModelLister interface {
	ListModels(ctx context.Context, m model.ModelConfig) (model.UpstreamModelList, error)
}

// Chunk 是两种 SSE 归一化后的唯一事件形态。
type Chunk struct {
	Delta string
	Done  bool
	Err   *ProviderError
}

// ProviderError 是 Provider 唯一的失败表示；Message 为固定安全摘要。
type ProviderError struct {
	Kind    string
	Status  int
	Message string
}

func (e *ProviderError) Error() string { return e.Message }

var (
	ErrUnknownProtocol = errors.New("不支持的模型协议")
	errInvalidResponse = &ProviderError{Kind: "invalid_response", Message: "上游响应格式非法"}
	errTimeout         = &ProviderError{Kind: "timeout", Message: "上游请求超时"}
	errUpstream        = &ProviderError{Kind: "upstream", Message: "上游服务不可用"}
	errAuth            = &ProviderError{Kind: "auth", Message: "上游鉴权失败"}
	errRateLimit       = &ProviderError{Kind: "rate_limit", Message: "上游限流"}
)

// Usage 别名保持接口签名与 SPEC 一致。
type Usage = model.Usage

// Registry 按协议选择 Provider；Register 可被测试替换为 fake。
type Registry struct {
	mu        sync.RWMutex
	providers map[string]Provider
}

// NewRegistry 注册两个内置实现。
func NewRegistry() *Registry {
	r := &Registry{providers: map[string]Provider{}}
	r.Register(&OpenAI{})
	r.Register(&Anthropic{})
	return r
}

// Register 覆盖同协议实现，便于集成测试注入 fake。
func (r *Registry) Register(p Provider) {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.providers[p.Protocol()] = p
}

// Get 返回协议对应的 Provider；未知协议归一化为 invalid_config 类错误。
func (r *Registry) Get(protocol string) (Provider, error) {
	r.mu.RLock()
	defer r.mu.RUnlock()
	p, ok := r.providers[protocol]
	if !ok {
		return nil, errors.New("不支持的模型协议: " + protocol)
	}
	return p, nil
}

// CodeFor 把 Kind 映射到 API 错误码；调用方只处理一种错误表示。
func CodeFor(err error) int {
	pe := AsProviderError(err)
	switch pe.Kind {
	case "timeout":
		return model.CodeTimeout
	case "auth":
		return model.CodeAuth
	case "rate_limit":
		return model.CodeRateLimit
	case "invalid_response":
		return model.CodeInvalidResp
	default:
		if err != nil && pe.Kind == "" {
			return model.CodeInternal
		}
		return model.CodeUpstream
	}
}

// ReasonFor 把 Kind 映射到 models/test 的 reason 枚举。
func ReasonFor(err error) string {
	if err == nil {
		return ""
	}
	pe := AsProviderError(err)
	if pe.Kind != "" {
		return pe.Kind
	}
	return "invalid_config"
}

// AsProviderError 归一化任意错误：非 ProviderError 一律当成不可分类的上游错误。
func AsProviderError(err error) *ProviderError {
	var pe *ProviderError
	if errors.As(err, &pe) && pe != nil {
		return pe
	}
	if err == nil {
		return &ProviderError{Kind: "upstream", Message: "上游服务不可用"}
	}
	return &ProviderError{Kind: "upstream", Message: "上游服务不可用"}
}
