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

// upstreamModelBudget 与测试连接同级：拉取上游模型列表是轻量元数据请求。
const upstreamModelBudget = 30 * time.Second

// ModelService 实现模型 CRUD、密钥脱敏与测试连接业务规则。
type ModelService struct {
	store    *store.Models
	registry *provider.Registry
	groups   *store.Groups
}

// groups 为可选依赖：遗留测试装配不传时跳过分组存在性校验，生产路径必传。
func NewModels(repo *store.Models, registry *provider.Registry, groups ...*store.Groups) *ModelService {
	s := &ModelService{store: repo, registry: registry}
	if len(groups) > 0 {
		s.groups = groups[0]
	}
	return s
}

func (s *ModelService) Create(uid string, in model.ModelWrite) (model.ModelView, error) {
	cfg, err := normalizeWrite(in, nil)
	if err != nil {
		return model.ModelView{}, err
	}
	if err = s.validateGroupID(uid, cfg.GroupID); err != nil {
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
		if err = s.validateGroupID(uid, cfg.GroupID); err != nil {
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
		// 只有显式传了 api_key 才重新加密；否则保留原有密文。
		// 归类等 PATCH 不传 key，若按空明文重加密会静默清空密钥。
		if in.APIKey != nil {
			cfg.APIKey, err = s.store.Seal(cfg.APIKeyPlain)
			if err != nil {
				return err
			}
		}
		f.Items[idx] = cfg
		return nil
	})
	if err != nil {
		return model.ModelView{}, mapNotFound(err)
	}
	final, err := s.store.Get(uid, id)
	if err != nil {
		return model.ModelView{}, mapNotFound(err)
	}
	masked := "[密钥需重新录入]"
	if !final.DecryptFailed {
		masked = secrets.Mask(final.APIKeyPlain)
	}
	return final.View(masked), nil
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

// AvailableModels 拉取指定模型配置对应上游的可用模型列表。
// 失败是预期业务结果：返回 ok=false + 安全摘要，不让表单被上游故障卡死；
// Message 绝不携带上游错误正文或密钥信息。
func (s *ModelService) AvailableModels(uid, id string) (model.UpstreamModelList, error) {
	cfg, err := s.ResolveForUse(uid, id)
	if err != nil {
		var ae *model.AppError
		if errors.As(err, &ae) && ae.Code == model.CodeDecrypt {
			return model.UpstreamModelList{OK: false, Models: []model.UpstreamModel{},
				Message: "密钥需重新录入：本地密钥已失效，请在 ③ API Key 填入有效密钥后点「获取模型列表」重试"}, nil
		}
		return model.UpstreamModelList{}, err
	}
	p, err := s.registry.Get(cfg.Protocol)
	if err != nil {
		return model.UpstreamModelList{OK: false, Models: []model.UpstreamModel{},
			Message: "不支持的模型协议"}, nil
	}
	lister, ok := p.(provider.ModelLister)
	if !ok {
		return model.UpstreamModelList{OK: false, Models: []model.UpstreamModel{},
			Message: "该协议暂不支持获取模型列表"}, nil
	}
	ctx, cancel := context.WithTimeout(context.Background(), upstreamModelBudget)
	defer cancel()
	result, err := lister.ListModels(ctx, cfg)
	if err != nil {
		return model.UpstreamModelList{OK: false, Models: []model.UpstreamModel{},
			Message: catalogFailureMessage(err)}, nil
	}
	// 服务端统一去重 + ID 升序：无论上游返回顺序如何，展示层保持确定序。
	result.Models = provider.DedupeModels(result.Models)
	if len(result.Models) == 0 {
		return model.UpstreamModelList{OK: true, Models: []model.UpstreamModel{},
			Message: "上游未返回任何模型，请手输模型名称"}, nil
	}
	return result, nil
}

// CatalogRequest 是「按内联配置拉模型列表」的请求体；
// 用于新增模型时还没落盘的场景，与 TestRequest 同范式。
type CatalogRequest struct {
	Protocol      string            `json:"protocol"`
	BaseURL       string            `json:"base_url"`
	APIKey        string            `json:"api_key"`
	CustomHeaders map[string]string `json:"custom_headers"`
}

// AvailableModelsInline 用未保存的内联配置拉上游模型列表（新增模型批量导入用）。
// 失败语义与 AvailableModels 一致：ok=false + 安全摘要，绝不回显密钥或上游正文。
func (s *ModelService) AvailableModelsInline(uid string, in CatalogRequest) (model.UpstreamModelList, error) {
	cfg, err := inlineCatalogConfig(in)
	if err != nil {
		return model.UpstreamModelList{OK: false, Models: []model.UpstreamModel{},
			Message: err.Error()}, nil
	}
	p, err := s.registry.Get(cfg.Protocol)
	if err != nil {
		return model.UpstreamModelList{OK: false, Models: []model.UpstreamModel{},
			Message: "不支持的模型协议"}, nil
	}
	lister, ok := p.(provider.ModelLister)
	if !ok {
		return model.UpstreamModelList{OK: false, Models: []model.UpstreamModel{},
			Message: "该协议暂不支持获取模型列表"}, nil
	}
	ctx, cancel := context.WithTimeout(context.Background(), upstreamModelBudget)
	defer cancel()
	result, err := lister.ListModels(ctx, cfg)
	if err != nil {
		return model.UpstreamModelList{OK: false, Models: []model.UpstreamModel{},
			Message: catalogFailureMessage(err)}, nil
	}
	result.Models = provider.DedupeModels(result.Models)
	if len(result.Models) == 0 {
		return model.UpstreamModelList{OK: true, Models: []model.UpstreamModel{},
			Message: "上游未返回任何模型"}, nil
	}
	return result, nil
}

// catalogFailureMessage 把 Provider 失败转成可操作提示；鉴权失败明确指向重新录入 Key，
// 其余保持固定安全摘要，绝不回显上游正文或密钥。
func catalogFailureMessage(err error) string {
	pe := provider.AsProviderError(err)
	if pe.Kind == "auth" {
		return "上游鉴权失败：API Key 无效或已禁用，请在 ③ API Key 重新录入有效密钥后点「获取模型列表」重试"
	}
	return "获取模型列表失败：" + pe.Message
}

func inlineCatalogConfig(in CatalogRequest) (model.ModelConfig, error) {
	// catalog 只用 base_url/headers/protocol/key 调 GET /models，model_name 不参与请求；
	// normalizeWrite 要求非空，这里填占位值并通过校验。
	modelName := "catalog-placeholder"
	write := model.ModelWrite{
		Protocol: &in.Protocol, BaseURL: &in.BaseURL, APIKey: &in.APIKey,
		CustomHeaders: in.CustomHeaders, ModelName: &modelName,
	}
	name := "inline-catalog"
	write.Name = &name
	return normalizeWrite(write, nil)
}
