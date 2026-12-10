package model

// GenerateSceneRequest 是 AI 生成场景/任务组合的入站请求。
type GenerateSceneRequest struct {
	Description string `json:"description"`
	ModelID     string `json:"model_id"`
}

// GenerateRulesRequest 是 AI 生成工作规则的入站请求。
// 四个上下文字段可选，仅作为生成时的参考，不写入任何存储。
type GenerateRulesRequest struct {
	Description string `json:"description"`
	ModelID     string `json:"model_id"`
	SceneKey    string `json:"scene_key,omitempty"`
	TaskType    string `json:"task_type,omitempty"`
	SceneLabel  string `json:"scene_label,omitempty"`
	TaskLabel   string `json:"task_label,omitempty"`
}

// SceneGeneration 是 POST /generate/scene 的 data；字段与契约逐字一致。
type SceneGeneration struct {
	SceneKey   string `json:"scene_key"`
	SceneLabel string `json:"scene_label"`
	TaskType   string `json:"task_type"`
	TaskLabel  string `json:"task_label"`
	Rules      string `json:"rules"`
}

// RulesGeneration 是 POST /generate/rules 的 data；rules 原样返回。
type RulesGeneration struct {
	Rules string `json:"rules"`
}
