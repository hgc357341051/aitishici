package service

import (
	"strconv"

	"promptenhancer/internal/model"
	"promptenhancer/internal/store"
)

// SessionService 实现分页参数校验与资源归属映射。
type SessionService struct{ store *store.Sessions }

func NewSessions(repo *store.Sessions) *SessionService {
	return &SessionService{store: repo}
}

// List 返回分页结果与「部分历史不可读」提示（放在信封 message 中）。
func (s *SessionService) List(uid, pageRaw, limitRaw string) (model.SessionPage, string, error) {
	page, err := parsePositive(pageRaw, 1)
	if err != nil {
		return model.SessionPage{}, "", err
	}
	limit, err := parseRange(limitRaw, 20, 1, 100)
	if err != nil {
		return model.SessionPage{}, "", err
	}
	items, partial, err := s.store.List(uid)
	if err != nil {
		return model.SessionPage{}, "", err
	}
	total := len(items)
	start := (page - 1) * limit
	if start > total {
		start = total
	}
	end := start + limit
	if end > total {
		end = total
	}
	pageItems := items[start:end]
	if pageItems == nil {
		pageItems = []model.SessionSummary{}
	}
	note := ""
	if partial {
		note = "部分历史不可读"
	}
	return model.SessionPage{
		Items: pageItems, Total: total, Page: page, Limit: limit, HasMore: end < total,
	}, note, nil
}

func (s *SessionService) Get(uid, id string) (model.Session, error) {
	if err := store.CheckName(id); err != nil {
		return model.Session{}, mapNotFound(err)
	}
	session, err := s.store.Get(uid, id)
	return session, mapNotFound(err)
}

func (s *SessionService) Delete(uid, id string) error {
	if err := store.CheckName(id); err != nil {
		return mapNotFound(err)
	}
	return mapNotFound(s.store.Delete(uid, id))
}

func parsePositive(raw string, fallback int) (int, error) {
	if raw == "" {
		return fallback, nil
	}
	n, err := strconv.Atoi(raw)
	if err != nil || n < 1 {
		return 0, model.NewError(model.CodeBadRequest, "page 必须是 ≥1 的整数")
	}
	return n, nil
}

func parseRange(raw string, fallback, min, max int) (int, error) {
	if raw == "" {
		return fallback, nil
	}
	n, err := strconv.Atoi(raw)
	if err != nil || n < min || n > max {
		return 0, model.NewError(model.CodeBadRequest, "limit 必须在 1-100 之间")
	}
	return n, nil
}
