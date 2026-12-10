// Package secrets 实现 API Key 的 AES-256-GCM 加解密。
package secrets

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"errors"
	"strings"

	"promptenhancer/internal/model"
)

const (
	alg        = "aes-256-gcm"
	keyDomain  = "prompt-enhancer/v1|"
	keySalt    = "|prompt-enhancer-salt-v1"
	nonceBytes = 12
)

var ErrDecrypt = errors.New("api key decrypt failed")

// Cipher 是存储层唯一依赖的加解密接口。
type Cipher interface {
	Encrypt(plain string) (*model.CipherValue, error)
	Decrypt(value *model.CipherValue) (string, error)
}

// AEAD 用机器 ID 与固定域分隔 salt 派生 32 字节密钥。
type AEAD struct{ key [32]byte }

// New 在 machineID 为空时直接失败，调用方必须让进程启动失败。
func New(machineID string) (*AEAD, error) {
	if strings.TrimSpace(machineID) == "" {
		return nil, errors.New("TRIM_SYS_MACHINE_ID 缺失，禁止明文存储 API Key")
	}
	seed := keyDomain + machineID + keySalt
	return &AEAD{key: sha256.Sum256([]byte(seed))}, nil
}

// Encrypt 对空字符串返回 nil，表示用户清空了 Key。
func (c *AEAD) Encrypt(plain string) (*model.CipherValue, error) {
	if plain == "" {
		return nil, nil
	}
	block, err := aes.NewCipher(c.key[:])
	if err != nil {
		return nil, err
	}
	gcm, err := cipher.NewGCM(block)
	if err != nil {
		return nil, err
	}
	nonce := make([]byte, nonceBytes)
	if _, err = rand.Read(nonce); err != nil {
		return nil, err
	}
	sealed := gcm.Seal(nil, nonce, []byte(plain), nil)
	return &model.CipherValue{
		Alg:        alg,
		Nonce:      base64.StdEncoding.EncodeToString(nonce),
		Ciphertext: base64.StdEncoding.EncodeToString(sealed),
	}, nil
}

// Decrypt 失败只返回哨兵错误，不暴露密文、nonce 或上层地址。
func (c *AEAD) Decrypt(value *model.CipherValue) (string, error) {
	if value == nil {
		return "", nil
	}
	if value.Alg != alg {
		return "", ErrDecrypt
	}
	nonce, err := base64.StdEncoding.DecodeString(value.Nonce)
	if err != nil || len(nonce) != nonceBytes {
		return "", ErrDecrypt
	}
	blob, err := base64.StdEncoding.DecodeString(value.Ciphertext)
	if err != nil {
		return "", ErrDecrypt
	}
	block, err := aes.NewCipher(c.key[:])
	if err != nil {
		return "", ErrDecrypt
	}
	gcm, err := cipher.NewGCM(block)
	if err != nil {
		return "", ErrDecrypt
	}
	plain, err := gcm.Open(nil, nonce, blob, nil)
	if err != nil {
		return "", ErrDecrypt
	}
	return string(plain), nil
}

// Mask 生成形如 sk-****abcd 的掩码；不泄露中间字符。
func Mask(plain string) string {
	if plain == "" {
		return ""
	}
	runes := []rune(plain)
	if len(runes) <= 8 {
		return "****"
	}
	return string(runes[:3]) + "****" + string(runes[len(runes)-4:])
}
