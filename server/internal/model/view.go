package model

// ModelView 是对外模型视图：把只写字段 api_key 换成 api_key_masked。
type ModelView struct {
	ID              string            `json:"id"`
	Name            string            `json:"name"`
	Protocol        string            `json:"protocol"`
	BaseURL         string            `json:"base_url"`
	APIKeyMasked    string            `json:"api_key_masked"`
	ModelName       string            `json:"model_name"`
	Capabilities    Capabilities      `json:"capabilities"`
	CustomHeaders   map[string]string `json:"custom_headers"`
	MaxInputTokens  *int              `json:"max_input_tokens"`
	MaxOutputTokens *int              `json:"max_output_tokens"`
	TimeoutMS       int               `json:"timeout_ms"`
	CreatedAt       string            `json:"created_at"`
	UpdatedAt       string            `json:"updated_at"`
}

// View 由服务层调用，masked 由 secrets.Mask 生成。
func (m ModelConfig) View(masked string) ModelView {
	return ModelView{
		ID: m.ID, Name: m.Name, Protocol: m.Protocol, BaseURL: m.BaseURL,
		APIKeyMasked: masked, ModelName: m.ModelName, Capabilities: m.Capabilities,
		CustomHeaders: m.CustomHeaders, MaxInputTokens: m.MaxInputTokens,
		MaxOutputTokens: m.MaxOutputTokens, TimeoutMS: m.TimeoutMS,
		CreatedAt: m.CreatedAt, UpdatedAt: m.UpdatedAt,
	}
}

// Usage 只随单次响应返回，不持久化汇总。
type Usage struct {
	PromptTokens     int `json:"prompt_tokens"`
	CompletionTokens int `json:"completion_tokens"`
}

// Elements 为六要素切分结果。
type Elements struct {
	InputInfo       string `json:"input_info"`
	Goal            string `json:"goal"`
	Context         string `json:"context"`
	Constraints     string `json:"constraints"`
	OutputStructure string `json:"output_structure"`
	Acceptance      string `json:"acceptance"`
}

// EnhanceRequest 与 openapi.yaml 的 EnhanceRequest 字段一致。
type EnhanceRequest struct {
	Input    string `json:"input"`
	Scene    string `json:"scene"`
	TaskType string `json:"task_type"`
	ModelID  string `json:"model_id"`
	Stream   bool   `json:"stream"`
}

// EnhanceResult 与 openapi.yaml 的 EnhanceResult 字段一致。
type EnhanceResult struct {
	ID        string   `json:"id"`
	Enhanced  string   `json:"enhanced"`
	Elements  Elements `json:"elements"`
	Usage     Usage    `json:"usage"`
	CreatedAt string   `json:"created_at"`
}

// TestResult 的失败是预期业务结果，不是服务端错误。
type TestResult struct {
	OK        bool   `json:"ok"`
	LatencyMS int64  `json:"latency_ms,omitempty"`
	Reason    string `json:"reason,omitempty"`
	Message   string `json:"message"`
}
