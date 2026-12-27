import { useState } from "react"
import {
    ChevronRight,
    CircleHelp,
    FishSymbol,
    LoaderCircle,
    Minus,
    Monitor,
    Moon,
    Play,
    Plus,
    ShieldCheck,
    Square,
    Sun,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
    Dialog,
    DialogContent,
    DialogDescription,
    DialogHeader,
    DialogTitle,
} from "@/components/ui/dialog"
import { desktop, phases, type Status, type Usage } from "./bridge"
import { Lake } from "./Lake"

type DialogName = "help" | "license" | null

function LicenseForm({ usage, onSuccess }: { usage: Usage; onSuccess: () => void }) {
    const [code, setCode] = useState("")
    const [error, setError] = useState("")
    const [checking, setChecking] = useState(false)
    if (usage.unlocked) return null
    return (
        <form
            className="grid gap-3"
            onSubmit={async (event) => {
                event.preventDefault()
                setChecking(true)
                try {
                    const result = await desktop().unlock(code.trim())
                    if (result.error) setError(result.error)
                    else onSuccess()
                } catch {
                    setError("授权检查失败，请重试")
                } finally {
                    setChecking(false)
                }
            }}
        >
            <Input
                aria-label="解锁码"
                placeholder="输入解锁码"
                type="password"
                autoComplete="off"
                value={code}
                onChange={(event) => setCode(event.target.value)}
            />
            {error && (
                <p className="text-sm text-destructive" role="alert">
                    {error}
                </p>
            )}
            <Button disabled={!code.trim() || checking}>确认解锁</Button>
        </form>
    )
}

export function Header({
    dark,
    onTheme,
    usage,
    dialog,
    onDialog,
    onUnlock,
}: {
    dark: boolean
    onTheme: () => void
    usage: Usage
    dialog: DialogName
    onDialog: (dialog: DialogName) => void
    onUnlock: () => void
}) {
    const remaining = Math.max(0, usage.limit - usage.used)
    const theme = dark ? "切换到浅色模式" : "切换到深色模式"
    return (
        <header className="topbar">
            <div className="page-width">
                <div className="brand">
                    <span>
                        <FishSymbol size={25} strokeWidth={2.25} />
                    </span>
                    阿超钓鱼助手
                </div>
                <Button variant="ghost" size="sm" className="usage" onClick={() => onDialog("license")}>
                    <ShieldCheck />
                    {usage.unlocked ? (
                        "已解锁"
                    ) : (
                        <>
                            授权剩余 <b>{remaining}</b> / {usage.limit} 次
                        </>
                    )}
                    <ChevronRight className="size-3.5" />
                </Button>
                <div className="divider" />
                <Button
                    variant="ghost"
                    size="icon"
                    aria-label="使用说明"
                    title="使用说明"
                    onClick={() => onDialog("help")}
                >
                    <CircleHelp className="size-[19px]" />
                </Button>
                <Button variant="ghost" size="icon" aria-label={theme} title={theme} onClick={onTheme}>
                    {dark ? <Sun className="size-[19px]" /> : <Moon className="size-[19px]" />}
                </Button>
            </div>
            <Dialog
                open={dialog !== null}
                onOpenChange={(open) => {
                    if (!open) onDialog(null)
                }}
            >
                <DialogContent>
                    {dialog === "help" ? (
                        <>
                            <DialogHeader>
                                <DialogTitle>使用说明</DialogTitle>
                                <DialogDescription>
                                    启动前请确认模拟器分辨率和游戏画面。
                                </DialogDescription>
                            </DialogHeader>
                            <ol className="grid list-decimal gap-3 pl-5 text-sm leading-6">
                                <li>
                                    打开 MuMu 模拟器，设置为 1600 × 900 横屏，保持游戏在前台的钓鱼界面。
                                </li>
                                <li>
                                    设置 1 到 999
                                    轮目标，点击「开始钓鱼」。首次连接需要几秒钟，连接过程可随时停止。
                                </li>
                                <li>
                                    更换鱼竿时，可在「时序」中调整开局长按收线时长。保存参数后，下次开始时生效。
                                </li>
                                <li>启动和关闭窗口时自动保存有效更改。编辑配置文件后请重新打开助手。</li>
                            </ol>
                        </>
                    ) : (
                        <>
                            <DialogHeader>
                                <DialogTitle>使用授权</DialogTitle>
                                <DialogDescription>
                                    {usage.unlocked
                                        ? `已解锁，累计使用 ${usage.used} 次。`
                                        : `已使用 ${usage.used} 次，剩余 ${remaining} 次。输入解锁码可解除次数限制。`}
                                </DialogDescription>
                            </DialogHeader>
                            <LicenseForm usage={usage} onSuccess={onUnlock} />
                        </>
                    )}
                </DialogContent>
            </Dialog>
        </header>
    )
}

export function Controls({
    dark,
    phase,
    cycles,
    onCycles,
    pending,
    onStart,
    onStop,
}: {
    dark: boolean
    phase: Status["phase"]
    cycles: string
    onCycles: (cycles: string) => void
    pending: boolean
    onStart: () => void
    onStop: () => void
}) {
    const active = phase === "running" || phase === "connecting" || phase === "stopping"
    const locked = active || pending
    const count = Number(cycles)
    return (
        <section className="banner" aria-label="钓鱼任务">
            <Lake dark={dark} />
            <div className="controls">
                <div className="flex items-center gap-3">
                    <h1>钓鱼控制台</h1>
                    <span role="status" className={"phase " + phase}>
                        {phases[phase]}
                    </span>
                </div>
                <p>
                    <Monitor size={15} />
                    MuMu 模拟器 · 1600 × 900 · 请保持游戏在钓鱼界面
                </p>
                <div className="control-line">
                    <label htmlFor="cycles">目标轮次</label>
                    <div className="stepper">
                        <Button
                            variant="ghost"
                            size="icon-sm"
                            aria-label="减少轮次"
                            disabled={locked || count <= 1}
                            onClick={() => onCycles(String(count - 1))}
                        >
                            <Minus />
                        </Button>
                        <Input
                            id="cycles"
                            inputMode="numeric"
                            maxLength={3}
                            disabled={locked}
                            value={cycles}
                            onChange={(event) => onCycles(event.target.value.replace(/\D/g, ""))}
                            onBlur={() => onCycles(String(Math.max(1, count)))}
                        />
                        <Button
                            variant="ghost"
                            size="icon-sm"
                            aria-label="增加轮次"
                            disabled={locked || count >= 999}
                            onClick={() => onCycles(String(count + 1))}
                        >
                            <Plus />
                        </Button>
                    </div>
                    <Button
                        size="lg"
                        className="action"
                        variant={active ? "destructive" : "default"}
                        disabled={pending || phase === "stopping"}
                        onClick={active ? onStop : onStart}
                    >
                        {phase === "stopping" ? (
                            <>
                                <LoaderCircle className="animate-spin" />
                                正在停止
                            </>
                        ) : active ? (
                            <>
                                <Square fill="currentColor" />
                                停止钓鱼
                            </>
                        ) : (
                            <>
                                <Play fill="currentColor" />
                                开始钓鱼
                            </>
                        )}
                    </Button>
                </div>
            </div>
        </section>
    )
}
