package model

// ModelView 是对外模型视图：把只写字段 api_key 换成 api_key_masked。
type ModelView struct {
	ID              string            `json:"id"`
	Name            string            `json:"name"`
	GroupID         string            `json:"group_id"`
	Enabled         bool              `json:"enabled"`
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
		ID: m.ID, Name: m.Name, GroupID: m.GroupID, Enabled: m.Enabled == nil || *m.Enabled,
		Protocol: m.Protocol, BaseURL: m.BaseURL,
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

// UpstreamModel 是上游供应商返回的单个模型基本信息；只保留列表展示所需字段。
type UpstreamModel struct {
	ID          string `json:"id"`
	DisplayName string `json:"display_name,omitempty"`
	OwnedBy     string `json:"owned_by,omitempty"`
}

// UpstreamModelList 是 GET /api/v1/models/available 的响应体。
// OK=false 表示上游拉取失败，是预期业务结果：HTTP 仍为 200，Message 说明原因，
// 前端据此提示并可手输模型名，不让表单被上游故障卡死。
type UpstreamModelList struct {
	OK      bool            `json:"ok"`
	Models  []UpstreamModel `json:"models"`
	Message string          `json:"message,omitempty"`
}

// ImportFailure 是批量导入中单条失败的原因明细。
type ImportFailure struct {
	ModelName string `json:"model_name"`
	Reason    string `json:"reason"`
}

// ImportResult 是 POST /api/v1/models/import 的响应体：部分成功是合法结果，
// 全部失败才返回错误信封。
type ImportResult struct {
	Created []ModelView     `json:"created"`
	Failed  []ImportFailure `json:"failed"`
}

// ImportRequest 是批量导入请求：同一供应商配置 + 一批上游模型名。
type ImportRequest struct {
	Base       ModelWrite `json:"base"`
	ModelNames []string   `json:"model_names"`
}

// BatchFailure 是批量操作中单条未命中的原因明细。
type BatchFailure struct {
	ID     string `json:"id"`
	Reason string `json:"reason"`
}

// BatchResult 是批量删除/启用禁用/归类的响应体：部分成功是合法结果，
// 不存在的 ID 只进 Failed，不中断同批其他条目，也不新增错误码。
type BatchResult struct {
	Succeeded int            `json:"succeeded"`
	Failed    []BatchFailure `json:"failed"`
}
