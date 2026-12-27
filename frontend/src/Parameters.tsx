import { memo, useState } from "react"
import { Check, CircleHelp, FileCog, RotateCcw, Save, SlidersHorizontal } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Switch } from "@/components/ui/switch"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import {
    Dialog,
    DialogClose,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
} from "@/components/ui/dialog"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import type { Config, FieldValue, Group } from "./bridge"

const hints: Record<string, string> = {
    cast_to_lift_ms: "从抛竿到第一次点击提竿的等待时间。",
    lift_to_hold_ms: "提竿后等待多久再开始长按收线。",
    hold_ms: "决定开局的力度条落点。更换鱼竿时优先调整这一项。",
    adjust_every_ms: "收线时检查力度和斩杀提示的间隔。",
    cast_verify_ms: "抛竿后等待多久再检查操作是否成功。",
    settle_timeout_s: "等待结算画面的最长时间。",
    click_per_sec: "正常收线期间每秒点击的次数。",
    high_px: "力度达到这个位置时暂停收线，降低张力。",
    low_px: "力度低于这个位置时提高收线频率。",
    thr_line: "力度条上阈值竖线的横坐标。",
    safe_max: "力度条的预警上限，影响低压恢复的触发位置。",
    tpl: "图标匹配的最低相似度，范围为 0 到 1。",
    panel_cream: "识别鱼饵面板的颜色占比，范围为 0 到 1。",
}

function Field({
    name,
    label,
    unit,
    value,
    invalid,
    onChange,
}: {
    name: string
    label: string
    unit: string
    value: FieldValue
    invalid: boolean
    onChange: (value: FieldValue) => void
}) {
    if (typeof value === "boolean") {
        return (
            <label className="toggle-field">
                {label}
                <Switch checked={value} onCheckedChange={onChange} />
            </label>
        )
    }
    if (Array.isArray(value)) {
        const swipe = value.length === 5
        const axes = swipe ? ["起点 X", "起点 Y", "终点 X", "终点 Y", "时长 ms"] : ["X", "Y"]
        return (
            <fieldset className={swipe ? "swipe-field" : "point-field"}>
                <legend>{label}</legend>
                <div>
                    {axes.map((axis, index) => (
                        <label key={axis}>
                            <span>{axis}</span>
                            <Input
                                aria-label={label + axis}
                                aria-invalid={invalid}
                                inputMode="numeric"
                                value={value[index]}
                                onChange={(event) => {
                                    const next = [...value]
                                    next[index] = event.target.value
                                    onChange(next)
                                }}
                            />
                        </label>
                    ))}
                </div>
            </fieldset>
        )
    }
    return (
        <div className="number-field">
            <div>
                <label htmlFor={name}>{label}</label>
                {hints[name] && (
                    <Tooltip>
                        <TooltipTrigger aria-label={label + "说明"}>
                            <CircleHelp size={13} />
                        </TooltipTrigger>
                        <TooltipContent className="max-w-60 leading-5">{hints[name]}</TooltipContent>
                    </Tooltip>
                )}
            </div>
            <div className="relative">
                <Input
                    id={name}
                    aria-invalid={invalid}
                    inputMode="decimal"
                    className={unit ? "pr-14" : ""}
                    value={value}
                    onChange={(event) => onChange(event.target.value)}
                />
                {unit && <span className="unit">{unit}</span>}
            </div>
        </div>
    )
}

type Props = {
    groups: Group[]
    config: Config
    group: string
    invalid?: string
    dirty: boolean
    pending: boolean
    onGroup: (key: string) => void
    onEdit: (config: Config) => void
    onSave: () => void
    onReset: () => void
    onOpen: () => void
}

export const Parameters = memo(function Parameters({
    groups,
    config,
    group,
    invalid,
    dirty,
    pending,
    onGroup,
    onEdit,
    onSave,
    onReset,
    onOpen,
}: Props) {
    const [confirm, setConfirm] = useState(false)
    return (
        <section className="panel params" aria-label="参数设置">
            <div className="panel-heading">
                <h2>
                    <SlidersHorizontal />
                    参数设置
                </h2>
                <Button variant="ghost" size="sm" onClick={onOpen}>
                    <FileCog />
                    打开配置文件
                </Button>
            </div>
            <Tabs value={group} onValueChange={onGroup}>
                <TabsList aria-label="参数分组">
                    {groups.map(([key, label]) => (
                        <TabsTrigger value={key} key={key}>
                            {label}
                        </TabsTrigger>
                    ))}
                </TabsList>
                {groups.map(([section, , fields]) => (
                    <TabsContent key={section} value={section}>
                        <fieldset className="fields" disabled={pending}>
                            {fields.map(([key, label, unit]) => (
                                <Field
                                    key={key}
                                    name={key}
                                    label={label}
                                    unit={unit}
                                    value={config[section][key]}
                                    invalid={invalid === section + "." + key}
                                    onChange={(value) =>
                                        onEdit({
                                            ...config,
                                            [section]: { ...config[section], [key]: value },
                                        })
                                    }
                                />
                            ))}
                        </fieldset>
                    </TabsContent>
                ))}
            </Tabs>
            <div className="panel-footer">
                <span className={dirty ? "modified" : ""}>
                    {dirty ? (
                        "有未保存的更改"
                    ) : (
                        <>
                            <Check size={15} />
                            已保存
                        </>
                    )}
                </span>
                <Button variant="ghost" disabled={pending} onClick={() => setConfirm(true)}>
                    <RotateCcw />
                    恢复默认
                </Button>
                <Button disabled={pending} onClick={onSave}>
                    <Save />
                    保存参数
                </Button>
            </div>
            <Dialog open={confirm} onOpenChange={setConfirm}>
                <DialogContent>
                    <DialogHeader>
                        <DialogTitle>恢复全部默认参数？</DialogTitle>
                        <DialogDescription>
                            将用默认值覆盖并保存全部 7 组参数。正在运行的任务不受影响。
                        </DialogDescription>
                    </DialogHeader>
                    <DialogFooter>
                        <DialogClose asChild>
                            <Button variant="outline">取消</Button>
                        </DialogClose>
                        <Button
                            onClick={() => {
                                setConfirm(false)
                                onReset()
                            }}
                        >
                            确认恢复
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>
        </section>
    )
})
