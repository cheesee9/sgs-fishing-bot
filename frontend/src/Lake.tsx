// 同一片湖景随明暗主题切换。岸线、树影和水波使用固定位置，刷新日志时画面保持稳定。
import { memo } from "react"

function Pines({ trees }: { trees: number[][] }) {
    return trees.map(([x, y, h], i) => (
        <use key={i} href="#fir" transform={`translate(${x} ${y}) scale(${h / 100})`} />
    ))
}

function Shore() {
    return (
        <g id="shore" fill="var(--shore)">
            <path d="M610 145l22-4 15-5 21-1 28-10 10-2 20-9 30-3 33-10 35-4v50H610Z" />
            <Pines
                trees={[
                    [648, 137, 13],
                    [659, 136, 21],
                    [672, 135, 36],
                    [681, 132, 26],
                    [690, 131, 45],
                    [703, 130, 69],
                    [715, 127, 42],
                    [728, 123, 62],
                    [737, 120, 49],
                    [746, 117, 90],
                    [760, 115, 64],
                    [773, 113, 104],
                    [789, 110, 80],
                    [799, 110, 122],
                    [814, 103, 67],
                ]}
            />
        </g>
    )
}

function Boat() {
    return (
        <g id="boat" transform="translate(538 159)" fill="#143e41">
            <path d="M-61-10Q-12-3 55-10L39 3H-41L-53-3Z" />
            <path d="M-59-9Q-10-2 54-9" stroke="#eef5d9" strokeWidth="1.6" fill="none" />
            <path d="M-22-8v-5h9l6-6 12 1 4 11m9 0v-8h14v8" />
            <path d="M-2-36c-5 2-6 10-5 15l-5 4 20 2c1-9 0-19-6-21Z" fill="#ea783a" />
            <path d="M-6-32l-5 7-10-2-1 4 14 3 6-9" fill="#ff9d4b" />
            <path d="M-6-40l1 6 6-1 2-8-8 1Z" />
            <path d="M-13-38q14-16 23-3Z" fill="#be632b" />
            <path d="M-13-38l11-10 12 7Z" fill="#ffc16b" />
            <path d="M-13-21Q-81-83-114-49" stroke="#164245" strokeWidth="1.7" fill="none" />
            <path d="M-114-49l-13 52" stroke="#225556" strokeWidth=".8" fill="none" />
            <path d="M-127 0v6" stroke="#f66e34" strokeWidth="3" strokeLinecap="round" />
        </g>
    )
}

export const Lake = memo(function Lake({ dark }: { dark: boolean }) {
    return (
        <svg
            className="lake"
            viewBox="0 0 820 200"
            preserveAspectRatio="xMaxYMid slice"
            aria-hidden="true"
        >
            <defs>
                <linearGradient id="sky" x2="0" y2="1">
                    <stop stopColor="var(--sky)" />
                    <stop offset=".65" stopColor="var(--horizon)" />
                </linearGradient>
                <linearGradient id="water" x2="0" y2="1">
                    <stop stopColor="var(--surface)" />
                    <stop offset="1" stopColor="var(--water)" />
                </linearGradient>
                <linearGradient id="fade">
                    <stop offset=".08" stopColor="var(--mist)" />
                    <stop offset=".32" stopColor="var(--mist)" stopOpacity=".92" />
                    <stop offset=".54" stopColor="var(--mist)" stopOpacity="0" />
                </linearGradient>
                <radialGradient id="glow">
                    <stop stopColor="var(--sun)" stopOpacity=".55" />
                    <stop offset="1" stopColor="var(--sun)" stopOpacity="0" />
                </radialGradient>
                <path
                    id="fir"
                    d="M0-100l-7 26 3-2-7 21 6-3-10 21 7-4-10 20 8-3-11 18 19-4v10h4v-10l18 4-10-17 7 2-11-20 8 4-10-21 7 3-8-21 4 2Z"
                />
                <path
                    id="gull"
                    fill="none"
                    stroke="var(--shore)"
                    strokeLinecap="round"
                    strokeWidth="1.6"
                    d="M-9-3Q-3-4 0 1Q3-5 9-6"
                />
            </defs>
            <path fill="url(#sky)" d="M0 0H820V135H0Z" />
            <circle cx="576" cy="70" r="126" fill="url(#glow)" />
            <circle cx="576" cy="70" r={dark ? 25 : 35} fill="var(--sun)" />
            {dark ? (
                Array.from({ length: 29 }, (_, i) => (
                    <circle
                        key={i}
                        cx={285 + ((i * 137) % 522)}
                        cy={9 + ((i * 31) % 63)}
                        r={i % 3 === 0 ? 1.1 : 0.6}
                        fill="#fcf5ce"
                    />
                ))
            ) : (
                <g opacity=".75">
                    <use href="#gull" transform="translate(413 48) rotate(-6)" />
                    <use href="#gull" transform="translate(386 38) scale(.72) rotate(12)" />
                    <use href="#gull" transform="translate(438 33) scale(.57)" />
                </g>
            )}
            <path
                fill="var(--ridge)"
                d="M75 124L227 50l40 14 18-5 42 16 23-3 22-12 24 9 29 15 18 1 38 11 27-11 20 1 35 15 34-18 26-4 26-16 17 1 49-28 54 19 51-23v110H75Z"
            />
            <path
                fill="var(--hills)"
                d="M170 56l60-14 59 39 26 5 16 11 36-7 19-9 17 3 48 18 23 11 23-3 20 3 25-6 50-3 54-22 20-4 30-17 22-2 34-21 68-24v124H170Z"
            />
            <g fill="var(--woods)">
                <path d="M170 74l58 11 42-4 45 14 23 3 54 15 44 6 13 5 29 4H170Zm359 53 49-8 36-9 12 2 46-16 31 3 30-14 87-30v78H529Z" />
                <Pines
                    trees={[
                        [315, 102, 30],
                        [329, 104, 39],
                        [342, 106, 23],
                        [355, 111, 34],
                        [369, 114, 22],
                        [379, 115, 28],
                        [393, 117, 17],
                        [404, 120, 14],
                        [413, 121, 10],
                        [610, 117, 13],
                        [621, 116, 17],
                        [630, 114, 11],
                        [643, 111, 19],
                        [653, 110, 26],
                        [667, 106, 18],
                        [682, 104, 31],
                        [696, 103, 24],
                        [710, 102, 61],
                        [725, 99, 39],
                        [739, 101, 61],
                        [750, 97, 53],
                        [761, 90, 78],
                        [786, 80, 74],
                        [818, 85, 92],
                    ]}
                />
            </g>
            <path fill="url(#water)" d="M0 128H820V200H0Z" />
            <path
                fill="var(--woods)"
                opacity=".24"
                d="M186 128h294l-46 5-42 1-15 5-86 12-105-5Zm334 0h300v39l-87-17-37-6-83-6-18-5Z"
            />
            <Shore />
            <use href="#shore" transform="translate(0 212) scale(1 -.45)" opacity=".23" />
            <g stroke="var(--glint)" strokeLinecap="round">
                {Array.from({ length: 43 }, (_, i) => (
                    <path
                        key={i}
                        opacity={0.28 + (i % 4) * 0.14}
                        strokeWidth={i % 3 === 0 ? 1.5 : 0.8}
                        d={`M${305 + ((i * 137) % 505)} ${130 + ((i * 23) % 70)}h${6 + ((i * 31) % 28)}`}
                    />
                ))}
                <path
                    strokeWidth="2"
                    d="M560 130h31m-39 4h43m-35 5h20m-11 5h24m-37 6h31m-38 20h48m-35 7h17m-27 9h38m-195-19h25"
                />
            </g>
            <use href="#boat" transform="translate(0 242) scale(1 -.49)" opacity=".18" />
            <Boat />
            <path
                d="M473 163h128m-103 4h77m-173-6h19m-69 8h24m352 11h16m-87-20h46"
                stroke="var(--shore)"
                opacity=".38"
            />
            <path fill="url(#fade)" d="M0 0H820V200H0Z" />
        </svg>
    )
})
