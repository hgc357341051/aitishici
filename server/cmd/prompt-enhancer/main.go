// 入口只做装配与生命周期调度；业务逻辑全部在 internal/ 分包内。
package main

import "os"

func main() {
	os.Exit(runCLI(os.Args[1:]))
}
