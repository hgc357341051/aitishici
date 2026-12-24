package model

// ModelGroup 是模型分组资源；分组与模型是独立资源，删除分组不删除模型。
// SortOrder 降序展示，与场景页既有范式一致。
type ModelGroup struct {
	ID        string `json:"id"`
	Name      string `json:"name"`
	SortOrder int    `json:"sort_order"`
	CreatedAt string `json:"created_at"`
	UpdatedAt string `json:"updated_at"`
}

// GroupWrite 用于 POST（全字段）与 PATCH（指针区分省略）。
type GroupWrite struct {
	Name      *string `json:"name"`
	SortOrder *int    `json:"sort_order"`
}
