import { memo, useEffect, useRef, useState } from "react"
import { Check, Copy, SquareTerminal, Trash2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Switch } from "@/components/ui/switch"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import type { LogLine, Status } from "./bridge"

function duration(seconds: number) {
    return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
        .map((n) => String(n).padStart(2, "0"))
        .join(":")
}

function logType(message: string) {
    if (message.includes("✗")) return "error"
    if (/[!⚠]/.test(message)) return "warning"
    if (/✓|★|就绪|已保存|已完成/.test(message)) return "success"
    return ""
}

const Messages = memo(function Messages({ lines }: { lines: LogLine[] }) {
    if (!lines.length) return <p className="no-logs">暂无运行日志</p>
    return lines.map(([time, text], i) => (
        <div className={logType(text)} key={i}>
            <time>{time}</time>
            <span>{text}</span>
        </div>
    ))
})

async function copyLogs(lines: LogLine[]) {
    const text = lines.map(([time, msg]) => time + "  " + msg).join("\n")
    try {
        await navigator.clipboard.writeText(text)
    } catch {
        // WebView2 的内嵌 HTML 在部分环境中没有 Clipboard API。
        const area = document.createElement("textarea")
        area.value = text
        area.style.cssText = "position:fixed;left:-200vw"
        document.body.appendChild(area)
        area.select()
        const copied = document.execCommand("copy")
        area.remove()
        if (!copied) throw new Error("复制失败")
    }
}

export function Logs({
    status,
    lines,
    target,
    onClear,
}: {
    status: Status
    lines: LogLine[]
    target: number
    onClear: () => void
}) {
    const [follow, setFollow] = useState(true)
    const [copied, setCopied] = useState("")
    const body = useRef<HTMLDivElement>(null)
    useEffect(() => {
        if (body.current && follow) body.current.scrollTop = body.current.scrollHeight
    }, [lines, follow])
    useEffect(() => {
        if (!copied) return
        const timer = setTimeout(() => setCopied(""), 1800)
        return () => clearTimeout(timer)
    }, [copied])

    return (
        <section className="panel logs" aria-label="运行日志">
            <div className="panel-heading">
                <h2>
                    <SquareTerminal />
                    运行日志
                </h2>
                <Tooltip>
                    <TooltipTrigger asChild>
                        <Button
                            variant="ghost"
                            size="icon-sm"
                            aria-label="复制日志"
                            disabled={!lines.length}
                            onClick={() =>
                                copyLogs(lines).then(
                                    () => setCopied("已复制"),
                                    () => setCopied("复制失败"),
                                )
                            }
                        >
                            {copied === "已复制" ? <Check /> : <Copy />}
                        </Button>
                    </TooltipTrigger>
                    <TooltipContent>复制日志</TooltipContent>
                </Tooltip>
                <Tooltip>
                    <TooltipTrigger asChild>
                        <Button
                            variant="ghost"
                            size="icon-sm"
                            aria-label="清空日志"
                            disabled={!lines.length}
                            onClick={onClear}
                        >
                            <Trash2 />
                        </Button>
                    </TooltipTrigger>
                    <TooltipContent>清空日志</TooltipContent>
                </Tooltip>
            </div>
            <dl className="stats">
                <div>
                    <dt>完成轮次</dt>
                    <dd>
                        {status.cycles}
                        <small> / {target}</small>
                    </dd>
                </div>
                <div>
                    <dt>运行时长</dt>
                    <dd>{duration(status.seconds)}</dd>
                </div>
                <div>
                    <dt>操作次数</dt>
                    <dd>{status.actions}</dd>
                </div>
            </dl>
            <div className="log-wrap">
                <div className="messages" ref={body} role="log" tabIndex={0}>
                    <Messages lines={lines} />
                </div>
            </div>
            <div className="panel-footer">
                <span role="status">{copied || `共 ${lines.length} 条`}</span>
                <label className="flex items-center gap-2">
                    自动滚动
                    <Switch checked={follow} onCheckedChange={setFollow} />
                </label>
            </div>
        </section>
    )
}
