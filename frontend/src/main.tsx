import { useCallback, useEffect, useRef, useState } from "react"
import { createRoot } from "react-dom/client"
import { AlertCircle, CheckCircle2, X } from "lucide-react"
import { TooltipProvider } from "@/components/ui/tooltip"
import { Button } from "@/components/ui/button"
import { Controls, Header } from "./Controls"
import { Parameters } from "./Parameters"
import { Logs } from "./Logs"
import { desktop, type Config, type InitialData, type Result } from "./bridge"
import "./index.css"

type Notice = { text: string; error?: boolean }

function App({ initial }: { initial: InitialData }) {
    const [status, setStatus] = useState(initial.status)
    const [lines, setLines] = useState(initial.status.messages)
    const [config, setConfig] = useState(initial.config)
    const [cycles, setCycles] = useState(String(initial.status.target))
    const [group, setGroup] = useState(initial.groups[0][0])
    const [dirty, setDirty] = useState(Boolean(initial.warning))
    const [invalid, setInvalid] = useState<string>()
    const [pending, setPending] = useState(false)
    const [notice, setNotice] = useState<Notice | undefined>(
        initial.warning ? { text: initial.warning, error: true } : undefined,
    )
    const [dialog, setDialog] = useState<"license" | "help" | null>(null)
    const [dark, setDark] = useState(false)

    useEffect(() => {
        document.documentElement.classList.toggle("dark", dark)
    }, [dark])
    useEffect(() => {
        if (!notice || notice.error) return
        const timer = setTimeout(() => setNotice(undefined), 2300)
        return () => clearTimeout(timer)
    }, [notice])

    // 每次读取会取走日志，串行读取，避免刷新和手动操作同时触发时丢失或乱序。
    const queue = useRef(Promise.resolve())
    const refresh = useCallback(() => {
        queue.current = queue.current
            .then(async () => {
                const next = await desktop().poll()
                setStatus(next)
                if (next.messages.length) {
                    setLines((previous) => [...previous, ...next.messages].slice(-600))
                }
            })
            .catch(() => setNotice({ text: "无法获取任务状态，正在重试", error: true }))
        return queue.current
    }, [])

    useEffect(() => {
        const active = ["connecting", "running", "stopping"].includes(status.phase)
        const timer = setInterval(refresh, active ? 400 : 1500)
        return () => clearInterval(timer)
    }, [refresh, status.phase])

    const edit = useCallback((draft: Config) => {
        setConfig(draft)
        setDirty(true)
        setInvalid(undefined)
        setNotice(undefined)
        window.pywebview.state.draft = draft
    }, [])

    const run = useCallback(
        async (request: () => Promise<Result>, success?: string) => {
            setPending(true)
            setNotice(undefined)
            try {
                const result = await request()
                if (result.error) {
                    if (result.field) {
                        setGroup(result.field.split(".")[0])
                        setInvalid(result.field)
                    }
                    setNotice({ text: result.error, error: true })
                } else {
                    if (result.config) {
                        setConfig(result.config)
                        setDirty(false)
                        setInvalid(undefined)
                        // pywebview 的状态代理拒绝重复写入相同值。
                        if (window.pywebview.state.draft) {
                            window.pywebview.state.draft = null
                        }
                    }
                    if (success) setNotice({ text: success })
                }
                await refresh()
            } catch (error) {
                setNotice({ text: "操作失败，" + String(error), error: true })
            } finally {
                setPending(false)
            }
        },
        [refresh],
    )

    function start() {
        if (!status.usage.unlocked && status.usage.used >= status.usage.limit) {
            setDialog("license")
            return
        }
        void run(() => desktop().start(Number(cycles), config))
    }

    const save = useCallback(() => run(() => desktop().save(config), "已保存全部参数"), [run, config])
    const reset = useCallback(
        () => run(() => desktop().save(initial.defaults), "已恢复默认参数"),
        [run, initial],
    )
    const open = useCallback(() => run(() => desktop().open_config()), [run])

    return (
        <TooltipProvider delayDuration={300}>
            <Header
                dark={dark}
                onTheme={() => setDark(!dark)}
                usage={status.usage}
                dialog={dialog}
                onDialog={setDialog}
                onUnlock={() => {
                    setDialog(null)
                    setNotice({ text: "已解锁，使用次数不再受限" })
                    void refresh()
                }}
            />
            <main className="page-width">
                <Controls
                    dark={dark}
                    phase={status.phase}
                    cycles={cycles}
                    onCycles={setCycles}
                    pending={pending}
                    onStart={start}
                    onStop={() => run(() => desktop().stop())}
                />
                <div className="workspace">
                    <Parameters
                        groups={initial.groups}
                        config={config}
                        group={group}
                        invalid={invalid}
                        dirty={dirty}
                        pending={pending}
                        onGroup={setGroup}
                        onEdit={edit}
                        onSave={save}
                        onReset={reset}
                        onOpen={open}
                    />
                    <Logs
                        status={status}
                        lines={lines}
                        onClear={() => setLines([])}
                        target={status.phase === "idle" ? Number(cycles) || 1 : status.target}
                    />
                </div>
            </main>
            {notice && (
                <div
                    className={"notice" + (notice.error ? " error" : "")}
                    role={notice.error ? "alert" : "status"}
                >
                    {notice.error ? <AlertCircle size={18} /> : <CheckCircle2 size={18} />}
                    {notice.text}
                    <Button
                        variant="ghost"
                        size="icon-xs"
                        aria-label="关闭提示"
                        onClick={() => setNotice(undefined)}
                    >
                        <X />
                    </Button>
                </div>
            )}
        </TooltipProvider>
    )
}

const root = createRoot(document.getElementById("root")!)

async function initialize() {
    try {
        const initial = await desktop().initialize()
        root.render(<App initial={initial} />)
    } catch (error) {
        root.render(
            <p className="p-8" role="alert">
                无法加载本地配置，{String(error)}
            </p>,
        )
    }
}

if (typeof window.pywebview?.api?.initialize === "function") {
    void initialize()
} else {
    root.render(<p className="p-8 text-muted-foreground">正在连接桌面助手，请通过应用程序打开…</p>)
    window.addEventListener("pywebviewready", initialize, { once: true })
}
