export type FieldValue = number | string | boolean | (string | number)[]
export type Config = Record<string, Record<string, FieldValue>>
export type Group = [string, string, [string, string, string][]]
export type Usage = { used: number; limit: number; unlocked: boolean }
export type LogLine = [string, string]

export const phases = {
    idle: "待机中",
    connecting: "连接中",
    running: "运行中",
    stopping: "停止中",
    stopped: "已停止",
    completed: "已完成",
    error: "任务出错",
}

export type Status = {
    phase: keyof typeof phases
    target: number
    cycles: number
    actions: number
    seconds: number
    usage: Usage
    messages: LogLine[]
}

export type InitialData = {
    warning?: string | null
    config: Config
    defaults: Config
    groups: Group[]
    status: Status
}

export type Result = { error?: string; field?: string; config?: Config }

interface DesktopApi {
    initialize(): Promise<InitialData>
    poll(): Promise<Status>
    open_config(): Promise<Result>
    unlock(code: string): Promise<Result>
    save(config: Config): Promise<Result>
    start(cycles: number, config: Config): Promise<Result>
    stop(): Promise<Result>
}

declare global {
    interface Window {
        pywebview: {
            api: DesktopApi
            state: { draft?: Config | null }
        }
    }
}

export function desktop() {
    return window.pywebview.api
}
