import {
    CircleHelp,
    FishSymbol,
    LoaderCircle,
    Minus,
    Monitor,
    Moon,
    Play,
    Plus,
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
    DialogTrigger,
} from "@/components/ui/dialog"
import { phases, type Status } from "./bridge"
import { Lake } from "./Lake"

export function Header({
    dark,
    onTheme,
    adbPath,
}: {
    dark: boolean
    onTheme: () => void
    adbPath: string | null
}) {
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
                <Dialog>
                    <DialogTrigger asChild>
                        <Button variant="ghost" size="icon" aria-label="使用说明" title="使用说明">
                            <CircleHelp className="size-[19px]" />
                        </Button>
                    </DialogTrigger>
                    <DialogContent className="max-h-[90vh] overflow-y-auto">
                        <DialogHeader>
                            <DialogTitle>使用说明</DialogTitle>
                            <DialogDescription>启动前请确认模拟器分辨率和游戏画面。</DialogDescription>
                        </DialogHeader>
                        <div className="grid min-w-0 gap-1.5 rounded-lg bg-muted p-3 text-sm">
                            <strong className="font-medium">MuMu ADB 路径</strong>
                            {adbPath ? (
                                <code className="select-all break-all text-xs leading-5">{adbPath}</code>
                            ) : (
                                <p className="text-muted-foreground">
                                    暂未找到。打开 MuMu 后点击「开始钓鱼」，助手会重新检测。
                                </p>
                            )}
                        </div>
                        <ol className="grid list-decimal gap-3 pl-5 text-sm leading-6">
                            <li>打开 MuMu 模拟器，设置为 1600 × 900 横屏，保持游戏在前台的钓鱼界面。</li>
                            <li>
                                设置 1 到 999
                                轮目标，点击「开始钓鱼」。首次连接需要几秒钟，连接过程可随时停止。
                            </li>
                            <li>
                                更换鱼竿时，可在「时序」中调整开局长按收线时长。保存参数后，下次开始时生效。
                            </li>
                            <li>启动和关闭窗口时自动保存有效更改。编辑配置文件后请重新打开助手。</li>
                        </ol>
                    </DialogContent>
                </Dialog>
                <Button variant="ghost" size="icon" aria-label={theme} title={theme} onClick={onTheme}>
                    {dark ? <Sun className="size-[19px]" /> : <Moon className="size-[19px]" />}
                </Button>
            </div>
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
