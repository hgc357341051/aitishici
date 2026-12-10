package model

// Session 是单会话完整内容，按 uid 分目录落盘。
type Session struct {
	ID        string   `json:"id"`
	UID       string   `json:"uid"`
	Scene     string   `json:"scene"`
	TaskType  string   `json:"task_type"`
	ModelID   string   `json:"model_id"`
	ModelName string   `json:"model_name"`
	Input     string   `json:"input"`
	Enhanced  string   `json:"enhanced"`
	Elements  Elements `json:"elements"`
	Usage     Usage    `json:"usage"`
	CreatedAt string   `json:"created_at"`
}

// SessionSummary 是 index.json 中的摘要项。
type SessionSummary struct {
	ID        string `json:"id"`
	Scene     string `json:"scene"`
	TaskType  string `json:"task_type"`
	Preview   string `json:"preview"`
	CreatedAt string `json:"created_at"`
}

// SessionPage 与 openapi.yaml 的 SessionPage 字段一致。
type SessionPage struct {
	Items   []SessionSummary `json:"items"`
	Total   int              `json:"total"`
	Page    int              `json:"page"`
	Limit   int              `json:"limit"`
	HasMore bool             `json:"hasMore"`
}
