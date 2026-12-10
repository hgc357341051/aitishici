package store

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"promptenhancer/internal/model"
)

const (
	schemaVersion = 1
	maxSessions   = 1000
)

// Sessions 是会话仓储，只做文件读写与索引维护。
type Sessions struct{ root string }

// NewSessions 创建仓储并确保用户根目录存在。
func NewSessions(dataDir string) (*Sessions, error) {
	root := filepath.Join(dataDir, "users")
	if err := os.MkdirAll(root, 0700); err != nil {
		return nil, err
	}
	return &Sessions{root: root}, nil
}

func (s *Sessions) dir(uid string) string {
	return filepath.Join(UserDir(s.root, uid), "sessions")
}

func (s *Sessions) indexPath(uid string) string {
	return filepath.Join(s.dir(uid), "index.json")
}

func (s *Sessions) sessionPath(uid, id string) string {
	return filepath.Join(s.dir(uid), id+".json")
}

type indexFile struct {
	Version int                    `json:"version"`
	Items   []model.SessionSummary `json:"items"`
}

// Save 先写会话文件，再更新索引；索引失败时下次读取会从会话文件重建。
func (s *Sessions) Save(uid string, sess model.Session) error {
	if err := checkName(sess.ID); err != nil {
		return err
	}
	lock, err := Acquire(s.indexPath(uid))
	if err != nil {
		return err
	}
	defer lock.Release()
	if err = os.MkdirAll(s.dir(uid), 0700); err != nil {
		return err
	}
	data, err := json.MarshalIndent(sess, "", "  ")
	if err != nil {
		return err
	}
	if err = WriteFileAtomic(s.sessionPath(uid, sess.ID), data, 0600); err != nil {
		return err
	}
	index, _ := s.readIndex(uid)
	summary := model.SessionSummary{
		ID: sess.ID, Scene: sess.Scene, TaskType: sess.TaskType,
		Preview: preview(sess.Input), CreatedAt: sess.CreatedAt,
	}
	items := []model.SessionSummary{summary}
	for _, item := range index.Items {
		if item.ID != sess.ID {
			items = append(items, item)
		}
	}
	sort.Slice(items, func(i, j int) bool { return items[i].CreatedAt > items[j].CreatedAt })
	if len(items) > maxSessions {
		for _, old := range items[maxSessions:] {
			_ = s.removeFile(s.sessionPath(uid, old.ID))
		}
		items = items[:maxSessions]
	}
	return s.writeIndex(uid, indexFile{Version: schemaVersion, Items: items})
}

func preview(input string) string {
	runes := []rune(input)
	if len(runes) > 60 {
		runes = runes[:60]
	}
	return string(runes)
}

func (s *Sessions) readIndex(uid string) (indexFile, error) {
	out := indexFile{Version: schemaVersion, Items: []model.SessionSummary{}}
	data, err := os.ReadFile(s.indexPath(uid))
	if errors.Is(err, os.ErrNotExist) {
		items, rerr := s.RebuildIndex(uid)
		return indexFile{Version: schemaVersion, Items: items}, rerr
	}
	if err != nil {
		return out, err
	}
	var f indexFile
	if err = json.Unmarshal(data, &f); err != nil || f.Version != schemaVersion {
		items, rerr := s.RebuildIndex(uid)
		return indexFile{Version: schemaVersion, Items: items}, rerr
	}
	if f.Items == nil {
		f.Items = []model.SessionSummary{}
	}
	return f, nil
}

func (s *Sessions) writeIndex(uid string, f indexFile) error {
	f.Version = schemaVersion
	data, err := json.MarshalIndent(f, "", "  ")
	if err != nil {
		return err
	}
	return WriteFileAtomic(s.indexPath(uid), data, 0600)
}

// RebuildIndex 以会话文件为准重建索引；损坏文件被跳过。
func (s *Sessions) RebuildIndex(uid string) ([]model.SessionSummary, error) {
	entries, err := os.ReadDir(s.dir(uid))
	if errors.Is(err, os.ErrNotExist) {
		return []model.SessionSummary{}, nil
	}
	if err != nil {
		return nil, err
	}
	items := []model.SessionSummary{}
	for _, entry := range entries {
		if entry.IsDir() || !strings.HasSuffix(entry.Name(), ".json") || entry.Name() == "index.json" {
			continue
		}
		data, rerr := os.ReadFile(filepath.Join(s.dir(uid), entry.Name()))
		if rerr != nil {
			continue
		}
		var sess model.Session
		if rerr = json.Unmarshal(data, &sess); rerr != nil || sess.ID == "" {
			continue
		}
		items = append(items, model.SessionSummary{
			ID: sess.ID, Scene: sess.Scene, TaskType: sess.TaskType,
			Preview: preview(sess.Input), CreatedAt: sess.CreatedAt,
		})
	}
	sort.Slice(items, func(i, j int) bool { return items[i].CreatedAt > items[j].CreatedAt })
	if len(items) > maxSessions {
		items = items[:maxSessions]
	}
	return items, nil
}

// List 返回摘要与「部分历史不可读」标记；损坏会话文件不影响主流程。
func (s *Sessions) List(uid string) ([]model.SessionSummary, bool, error) {
	index, err := s.readIndex(uid)
	if err != nil {
		return nil, false, err
	}
	entries, err := os.ReadDir(s.dir(uid))
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return index.Items, false, nil
		}
		return nil, false, err
	}
	partial := false
	known := make(map[string]bool, len(index.Items))
	for _, item := range index.Items {
		known[item.ID] = true
	}
	for _, entry := range entries {
		if entry.IsDir() || !strings.HasSuffix(entry.Name(), ".json") || entry.Name() == "index.json" {
			continue
		}
		id := strings.TrimSuffix(entry.Name(), ".json")
		if !known[id] {
			partial = true
		}
	}
	return index.Items, partial, nil
}

// Get 读取单会话完整内容。
func (s *Sessions) Get(uid, id string) (model.Session, error) {
	if err := checkName(id); err != nil {
		return model.Session{}, err
	}
	data, err := os.ReadFile(s.sessionPath(uid, id))
	if errors.Is(err, os.ErrNotExist) {
		return model.Session{}, ErrNotFound
	}
	if err != nil {
		return model.Session{}, err
	}
	var sess model.Session
	if err = json.Unmarshal(data, &sess); err != nil {
		return model.Session{}, errors.New("会话文件损坏")
	}
	return sess, nil
}

func (s *Sessions) removeFile(path string) error {
	fi, err := os.Lstat(path)
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	if err != nil {
		return err
	}
	if fi.Mode()&os.ModeSymlink != 0 {
		return errors.New("拒绝删除符号链接")
	}
	return os.Remove(path)
}

// Delete 删除会话文件并同步索引；文件不存在返回 ErrNotFound。
func (s *Sessions) Delete(uid, id string) error {
	if err := checkName(id); err != nil {
		return err
	}
	lock, err := Acquire(s.indexPath(uid))
	if err != nil {
		return err
	}
	defer lock.Release()
	path := s.sessionPath(uid, id)
	if _, err = os.Lstat(path); errors.Is(err, os.ErrNotExist) {
		return ErrNotFound
	} else if err != nil {
		return err
	}
	if err = s.removeFile(path); err != nil {
		return err
	}
	index, _ := s.readIndex(uid)
	items := []model.SessionSummary{}
	for _, item := range index.Items {
		if item.ID != id {
			items = append(items, item)
		}
	}
	return s.writeIndex(uid, indexFile{Version: schemaVersion, Items: items})
}
