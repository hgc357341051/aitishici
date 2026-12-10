/// <reference types="vite/client" />

/** 由 vite.config.ts 在构建时读取 package/manifest 的 version 注入。
 *  关于页不写死版本字符串；发布方升位后重新构建即自动同步（SPEC §15.4 / Q5）。 */
declare const __APP_VERSION__: string
