package provider

import (
	"bufio"
	"context"
	"errors"
	"strings"
	"sync/atomic"
	"time"
)

// sseParser 接收当前 event 名与 data 载荷，返回增量、结束标记或归一化错误。
type sseParser func(event, data string) (delta string, done bool, pe *ProviderError)

// runSSE 是所有 Provider 共用的 SSE 读取骨架：4MB 上限、1MB 行缓冲、
// 15s 首字节预算、缺结束标记判 invalid_response。
func runSSE(ctx context.Context, target string, payload any, headers map[string]string, parse sseParser) <-chan Chunk {
	chunks := make(chan Chunk, 16)
	go func() {
		defer close(chunks)
		defer func() {
			if recover() != nil {
				emit(ctx, chunks, Chunk{Err: errInvalidResponse}, false)
			}
		}()
		client := newClient()
		req, err := newRequest(ctx, httpMethodPost, target, payload, headers)
		if err != nil {
			emit(ctx, chunks, Chunk{Err: errInvalidResponse}, false)
			return
		}
		resp, err := client.Do(req)
		if err != nil {
			emit(ctx, chunks, Chunk{Err: doError(ctx, err)}, false)
			return
		}
		defer resp.Body.Close()
		if resp.StatusCode < 200 || resp.StatusCode >= 300 {
			emit(ctx, chunks, Chunk{Err: statusError(resp.StatusCode)}, false)
			return
		}
		scanner := bufio.NewScanner(limitBody(resp.Body))
		scanner.Buffer(make([]byte, 4096), 1<<20)
		var gotFirst, firstTimeout atomic.Bool
		timer := time.AfterFunc(firstByteBudget, func() {
			if !gotFirst.Load() {
				firstTimeout.Store(true)
				_ = resp.Body.Close()
			}
		})
		defer timer.Stop()
		event := ""
		sawEnd := false
		for scanner.Scan() {
			line := strings.TrimRight(scanner.Text(), "\r")
			if line == "" || strings.HasPrefix(line, ":") {
				continue
			}
			if strings.HasPrefix(line, "event:") {
				event = strings.TrimSpace(strings.TrimPrefix(line, "event:"))
				continue
			}
			if !strings.HasPrefix(line, "data:") {
				continue
			}
			data := strings.TrimSpace(strings.TrimPrefix(line, "data:"))
			if data == "[DONE]" {
				sawEnd = true
				break
			}
			gotFirst.Store(true)
			delta, done, pe := parse(event, data)
			if pe != nil {
				emit(ctx, chunks, Chunk{Err: pe}, false)
				return
			}
			if delta != "" && !emit(ctx, chunks, Chunk{Delta: delta}, true) {
				return
			}
			if done {
				sawEnd = true
				break
			}
		}
		if firstTimeout.Load() {
			emit(ctx, chunks, Chunk{Err: errTimeout}, false)
			return
		}
		if scanErr := scanner.Err(); scanErr != nil {
			if errors.Is(scanErr, errBodyTooLarge) {
				emit(ctx, chunks, Chunk{Err: errInvalidResponse}, false)
			} else if errors.Is(ctx.Err(), context.DeadlineExceeded) {
				emit(ctx, chunks, Chunk{Err: errTimeout}, false)
			}
			return
		}
		if !sawEnd {
			emit(ctx, chunks, Chunk{Err: errInvalidResponse}, false)
			return
		}
		emit(ctx, chunks, Chunk{Done: true}, false)
	}()
	return chunks
}

// emit 区分中途增量与终态：终态非阻塞写，避免客户端断开后 goroutine 卡死。
func emit(ctx context.Context, chunks chan<- Chunk, chunk Chunk, blocking bool) bool {
	if !blocking {
		select {
		case chunks <- chunk:
			return true
		default:
			return false
		}
	}
	select {
	case chunks <- chunk:
		return true
	case <-ctx.Done():
		return false
	}
}

const httpMethodPost = "POST"
const httpMethodGet = "GET"
