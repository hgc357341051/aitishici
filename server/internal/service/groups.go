package service

import (
	"unicode/utf8"

	"promptenhancer/internal/model"
	"promptenhancer/internal/store"
)

const maxGroups = 20

// GroupService 实现分组 CRUD；删除分组只把成员回落未分组，绝不级联删除模型。
type GroupService struct {
	groups *store.Groups
	models *store.Models
}

func NewGroups(repo *store.Groups, models *store.Models) *GroupService {
	return &GroupService{groups: repo, models: models}
}

func (s *GroupService) List(uid string) ([]model.ModelGroup, error) {
	return s.groups.List(uid)
}

func (s *GroupService) Create(uid string, in model.GroupWrite) (model.ModelGroup, error) {
	name, err := normalizeGroupName(in.Name)
	if err != nil {
		return model.ModelGroup{}, err
	}
	order := 0
	if in.SortOrder != nil {
		order = *in.SortOrder
	}
	var created model.ModelGroup
	err = s.groups.Mutate(uid, func(f *store.GroupsFile) error {
		if len(f.Items) >= maxGroups {
			return model.NewError(model.CodeConflict, "最多只能创建 20 个分组")
		}
		for _, g := range f.Items {
			if g.Name == name {
				return model.NewError(model.CodeConflict, "同名分组已存在，请改名")
			}
		}
		id, err := model.NewID()
		if err != nil {
			return err
		}
		if in.SortOrder == nil {
			for _, g := range f.Items {
				if g.SortOrder >= order {
					order = g.SortOrder + 1
				}
			}
		}
		created = model.ModelGroup{ID: id, Name: name, SortOrder: order,
			CreatedAt: store.Now(), UpdatedAt: store.Now()}
		f.Items = append(f.Items, created)
		return nil
	})
	if err != nil {
		return model.ModelGroup{}, err
	}
	return created, nil
}

func (s *GroupService) Update(uid, id string, in model.GroupWrite) (model.ModelGroup, error) {
	if err := store.CheckName(id); err != nil {
		return model.ModelGroup{}, mapNotFound(err)
	}
	var updated model.ModelGroup
	err := s.groups.Mutate(uid, func(f *store.GroupsFile) error {
		idx := -1
		for i := range f.Items {
			if f.Items[i].ID == id {
				idx = i
				break
			}
		}
		if idx < 0 {
			return errNotFound
		}
		if in.Name != nil {
			name, err := normalizeGroupName(in.Name)
			if err != nil {
				return err
			}
			for i, g := range f.Items {
				if i != idx && g.Name == name {
					return model.NewError(model.CodeConflict, "同名分组已存在，请改名")
				}
			}
			f.Items[idx].Name = name
		}
		if in.SortOrder != nil {
			f.Items[idx].SortOrder = *in.SortOrder
		}
		f.Items[idx].UpdatedAt = store.Now()
		updated = f.Items[idx]
		return nil
	})
	if err != nil {
		return model.ModelGroup{}, mapNotFound(err)
	}
	return updated, nil
}

// Delete 先删分组，再把成员 group_id 置空；成员模型、密钥、历史一律保留。
func (s *GroupService) Delete(uid, id string) error {
	if err := store.CheckName(id); err != nil {
		return mapNotFound(err)
	}
	err := s.groups.Mutate(uid, func(f *store.GroupsFile) error {
		for i, g := range f.Items {
			if g.ID == id {
				f.Items = append(f.Items[:i], f.Items[i+1:]...)
				return nil
			}
		}
		return errNotFound
	})
	if err != nil {
		return mapNotFound(err)
	}
	return mapNotFound(s.models.Mutate(uid, func(f *store.ModelsFile) error {
		for i := range f.Items {
			if f.Items[i].GroupID == id {
				f.Items[i].GroupID = ""
			}
		}
		return nil
	}))
}

func normalizeGroupName(in *string) (string, error) {
	if in == nil {
		return "", model.NewError(model.CodeBadRequest, "name 不能为空")
	}
	name := *in
	if n := utf8.RuneCountInString(name); n < 1 || n > 30 {
		return "", model.NewError(model.CodeBadRequest, "name 长度必须在 1-30 字符之间")
	}
	return name, nil
}
