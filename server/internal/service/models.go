package service

import (
	"context"
	"errors"
	"time"

	"promptenhancer/internal/model"
	"promptenhancer/internal/provider"
	"promptenhancer/internal/secrets"
	"promptenhancer/internal/store"
)

const testBudget = 8 * time.Second

// ModelService 实现模型 CRUD、密钥脱敏与测试连接业务规则。
type ModelService struct {
	store    *store.Models
	registry *provider.Registry
}

func NewModels(repo *store.Models, registry *provider.Registry) *ModelService {
	return &ModelService{store: repo, registry: registry}
}

func (s *ModelService) List(uid string) ([]model.ModelView, error) {
	items, err := s.store.List(uid)
	if err != nil {
		return nil, err
	}
	views := make([]model.ModelView, 0, len(items))
	for _, item := range items {
		masked := "[密钥需重新录入]"
		if !item.DecryptFailed {
			masked = secrets.Mask(item.APIKeyPlain)
		}
		views = append(views, item.View(masked))
	}
	return views, nil
}

func (s *ModelService) Create(uid string, in model.ModelWrite) (model.ModelView, error) {
	cfg, err := normalizeWrite(in, nil)
	if err != nil {
		return model.ModelView{}, err
	}
	cfg.ID, err = model.NewID()
	if err != nil {
		return model.ModelView{}, err
	}
	cfg.CreatedAt, cfg.UpdatedAt = store.Now(), store.Now()
	cfg.APIKey, err = s.store.Seal(cfg.APIKeyPlain)
	if err != nil {
		return model.ModelView{}, err
	}
	err = s.store.Mutate(uid, func(f *store.ModelsFile) error {
		for _, item := range f.Items {
			if item.Name == cfg.Name {
				return model.NewError(model.CodeConflict, "同名模型已存在，请改名")
			}
		}
		f.Items = append(f.Items, cfg)
		return nil
	})
	if err != nil {
		return model.ModelView{}, err
	}
	return cfg.View(secrets.Mask(cfg.APIKeyPlain)), nil
}

func (s *ModelService) Update(uid, id string, in model.ModelWrite) (model.ModelView, error) {
	if err := store.CheckName(id); err != nil {
		return model.ModelView{}, mapNotFound(err)
	}
	var updated model.ModelConfig
	err := s.store.Mutate(uid, func(f *store.ModelsFile) error {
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
		base := f.Items[idx]
		cfg, err := normalizeWrite(in, &base)
		if err != nil {
			return err
		}
		for i, item := range f.Items {
			if i != idx && item.Name == cfg.Name {
				return model.NewError(model.CodeConflict, "同名模型已存在，请改名")
			}
		}
		cfg.ID = base.ID
		cfg.CreatedAt = base.CreatedAt
		cfg.UpdatedAt = store.Now()
		cfg.APIKey, err = s.store.Seal(cfg.APIKeyPlain)
		if err != nil {
			return err
		}
		f.Items[idx] = cfg
		updated = cfg
		return nil
	})
	if err != nil {
		return model.ModelView{}, mapNotFound(err)
	}
	return updated.View(secrets.Mask(updated.APIKeyPlain)), nil
}

func (s *ModelService) Delete(uid, id string) error {
	if err := store.CheckName(id); err != nil {
		return mapNotFound(err)
	}
	err := s.store.Mutate(uid, func(f *store.ModelsFile) error {
		for i, item := range f.Items {
			if item.ID == id {
				f.Items = append(f.Items[:i], f.Items[i+1:]...)
				return nil
			}
		}
		return errNotFound
	})
	return mapNotFound(err)
}

// ResolveForUse 返回可用于调用的明文 Key；解密失败必须显式报错。
func (s *ModelService) ResolveForUse(uid, id string) (model.ModelConfig, error) {
	m, err := s.store.Get(uid, id)
	if err != nil {
		return model.ModelConfig{}, mapNotFound(err)
	}
	if m.DecryptFailed || m.APIKeyPlain == "" {
		return model.ModelConfig{}, model.NewError(model.CodeDecrypt, "密钥需重新录入")
	}
	return m, nil
}

// Test 的失败按契约返回 HTTP 200 + ok=false，不抛给 HTTP 层。
func (s *ModelService) Test(uid string, in model.TestRequest) (model.TestResult, error) {
	var cfg model.ModelConfig
	var err error
	if in.ModelID != "" {
		cfg, err = s.ResolveForUse(uid, in.ModelID)
		if err != nil {
			var ae *model.AppError
			if errors.As(err, &ae) && ae.Code == model.CodeDecrypt {
				return model.TestResult{OK: false, Reason: "invalid_config", Message: "密钥需重新录入"}, nil
			}
			return model.TestResult{}, err
		}
	} else {
		cfg, err = inlineTestConfig(in)
		if err != nil {
			return model.TestResult{OK: false, Reason: "invalid_config", Message: err.Error()}, nil
		}
	}
	p, err := s.registry.Get(cfg.Protocol)
	if err != nil {
		return model.TestResult{OK: false, Reason: "invalid_config", Message: "不支持的模型协议"}, nil
	}
	ctx, cancel := context.WithTimeout(context.Background(), testBudget)
	defer cancel()
	start := time.Now()
	result := p.TestConnection(ctx, cfg)
	result.LatencyMS = time.Since(start).Milliseconds()
	return result, nil
}
