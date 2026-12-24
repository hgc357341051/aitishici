// Package model 定义跨层共享的数据结构。本包不依赖任何上层包。
package model

const (
	ProtocolOpenAI    = "openai_compatible"
	ProtocolAnthropic = "anthropic"
)

// Capabilities 仅保存与透传；MVP 不发起工具调用、不处理多模态。
type Capabilities struct {
	Tools          bool `json:"tools"`
	Images         bool `json:"images"`
	Multimodal     bool `json:"multimodal"`
	Thinking       bool `json:"thinking"`
	CustomProtocol bool `json:"custom_protocol"`
	ResponsesAPI   bool `json:"responses_api"`
}

// CipherValue 是 API Key 的落盘形态，前端永不接收。
type CipherValue struct {
	Alg        string `json:"alg"`
	Nonce      string `json:"nonce"`
	Ciphertext string `json:"ciphertext"`
}

// ModelConfig 是存储与 Provider 共用的模型配置。
// APIKeyPlain 只在内存中存在，永不序列化、永不落盘、永不写日志。
type ModelConfig struct {
	ID              string            `json:"id"`
	Name            string            `json:"name"`
	// GroupID 是可选归类字段：旧数据缺失时为空字符串，表示未分组，无需迁移。
	GroupID string `json:"group_id,omitempty"`
	// Enabled 用指针区分「旧数据未设置」与「显式禁用」：nil 视为启用，零迁移。
	Enabled         *bool             `json:"enabled,omitempty"`
	Protocol        string            `json:"protocol"`
	BaseURL         string            `json:"base_url"`
	APIKey          *CipherValue      `json:"api_key,omitempty"`
	ModelName       string            `json:"model_name"`
	Capabilities    Capabilities      `json:"capabilities"`
	CustomHeaders   map[string]string `json:"custom_headers"`
	MaxInputTokens  *int              `json:"max_input_tokens"`
	MaxOutputTokens *int              `json:"max_output_tokens"`
	TimeoutMS       int               `json:"timeout_ms"`
	CreatedAt       string            `json:"created_at"`
	UpdatedAt       string            `json:"updated_at"`
	APIKeyPlain     string            `json:"-"`
	DecryptFailed   bool              `json:"-"`
}

// ModelWrite 同时用于 POST（全字段）与 PATCH（指针区分省略）。
// api_key 省略 = nil；空字符串 = 清空。
type ModelWrite struct {
	Name            *string           `json:"name"`
	GroupID         *string           `json:"group_id"`
	Enabled         *bool             `json:"enabled"`
	Protocol        *string           `json:"protocol"`
	BaseURL         *string           `json:"base_url"`
	APIKey          *string           `json:"api_key"`
	ModelName       *string           `json:"model_name"`
	Capabilities    *Capabilities     `json:"capabilities"`
	CustomHeaders   map[string]string `json:"custom_headers"`
	MaxInputTokens  *int              `json:"max_input_tokens"`
	MaxOutputTokens *int              `json:"max_output_tokens"`
	TimeoutMS       *int              `json:"timeout_ms"`
}

// TestRequest 支持 model_id 与内联配置两种形态。
type TestRequest struct {
	ModelID       string            `json:"model_id"`
	Protocol      *string           `json:"protocol"`
	BaseURL       *string           `json:"base_url"`
	APIKey        *string           `json:"api_key"`
	ModelName     *string           `json:"model_name"`
	CustomHeaders map[string]string `json:"custom_headers"`
	TimeoutMS     *int              `json:"timeout_ms"`
}
