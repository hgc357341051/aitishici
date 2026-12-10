package provider

import (
	"context"

	"promptenhancer/internal/model"
)

// usageSinkKey 让增强服务接收流式用量，而不改变 SPEC 签发的 Chunk 三字段结构。
type usageSinkKey struct{}

// WithUsageSink 把用量接收器放入 context；Provider 在拿到 usage 时回填。
func WithUsageSink(ctx context.Context, sink *model.Usage) context.Context {
	return context.WithValue(ctx, usageSinkKey{}, sink)
}

func setUsage(ctx context.Context, usage model.Usage) {
	if sink, ok := ctx.Value(usageSinkKey{}).(*model.Usage); ok && sink != nil {
		*sink = usage
	}
}

// SetUsage 供 Provider 实现（含测试替身）回填流式用量。
func SetUsage(ctx context.Context, usage model.Usage) { setUsage(ctx, usage) }
