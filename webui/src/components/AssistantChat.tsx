// 用電小助手 (本機展示版) —— 右下角浮動按鈕 + 對話面板。
// 後端未啟用 (線上部署) 時整個元件不出現。模型只負責聽懂問題;結論與數字由後端潮流計算產生。
import { CloseOutlined, RobotOutlined, SendOutlined } from "@ant-design/icons";
import { Button, FloatButton, Input, Spin } from "antd";
import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { AssistantContext, AssistantReply } from "../api/types";

type Msg = { id: number; me: true; text: string } | { id: number; me: false; reply?: AssistantReply; error?: string };

const EXAMPLES = ["A棟加200kW充電樁會過載嗎?", "J棟還能增加多少用電?", "行政大樓由哪台變壓器供電?"];
const LEVEL = {
  ok: { bg: "#f6ffed", border: "#b7eb8f", color: "#237804" },
  warn: { bg: "#fffbe6", border: "#ffe58f", color: "#ad4e00" },
  bad: { bg: "#fff2f0", border: "#ffccc7", color: "#cf1322" },
  info: { bg: "#e6f4ff", border: "#91caff", color: "#0958d9" },
};
let seq = 0;

function Reply({ r, active, onPick }: { r: AssistantReply; active: boolean; onPick: (id: string, label: string) => void }) {
  const lv = r.level ? LEVEL[r.level] : null;
  return (
    <>
      {r.understood && <div style={{ fontSize: 12.5, color: "#666", marginBottom: 6 }}>我的理解:<b style={{ color: "#333" }}>{r.understood}</b></div>}
      <div style={lv ? { background: lv.bg, border: `1px solid ${lv.border}`, borderRadius: 6, padding: "6px 10px" } : undefined}>
        <div style={{ fontWeight: 700, fontSize: lv ? 16 : 14, color: lv?.color }}>{r.title}</div>
        {r.text && <div style={{ fontSize: 13 }}>{r.text}</div>}
      </div>
      {r.rows.map((x) => (
        <div key={x.label} style={{ display: "flex", justifyContent: "space-between", gap: 10, fontSize: 13, padding: "5px 0", borderBottom: "1px solid #f0f0f0" }}>
          <span style={{ color: "#666" }}>{x.label}</span><span className="num-tab" style={{ textAlign: "right" }}>{x.value}</span>
        </div>
      ))}
      {r.options.length > 0 && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
          {r.options.map((o) => <Button key={o.id} size="small" disabled={!active} onClick={() => onPick(o.id, o.label)}>{o.label}</Button>)}
        </div>
      )}
      {r.notes.length > 0 && (
        <ul style={{ margin: "8px 0 0", paddingLeft: 16, fontSize: 12, color: "#777", lineHeight: 1.6 }}>
          {r.notes.map((n) => <li key={n}>{n}</li>)}
        </ul>
      )}
    </>
  );
}

export default function AssistantChat() {
  const [enabled, setEnabled] = useState(false);
  const [online, setOnline] = useState(false);
  const [open, setOpen] = useState(false);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const ctx = useRef<AssistantContext | null>(null);
  const end = useRef<HTMLDivElement>(null);

  // 載入時、以及每次打開面板時確認狀態 (Ollama 可能中途開關)
  useEffect(() => {
    api.assistantStatus().then((s) => { setEnabled(s.enabled); setOnline(s.online); }).catch(() => setOnline(false));
  }, [open]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [msgs, busy]);

  const send = async (message: string, shown = message) => {
    if (!message.trim() || busy) return;
    setText("");
    setBusy(true);
    setMsgs((m) => [...m, { id: ++seq, me: true, text: shown }]);
    try {
      const reply = await api.assistantChat(message, ctx.current);
      ctx.current = reply.context ?? null;
      setOnline(true);
      setMsgs((m) => [...m, { id: ++seq, me: false, reply }]);
    } catch (e) {
      setMsgs((m) => [...m, { id: ++seq, me: false, error: String((e as Error).message ?? e) }]);
      api.assistantStatus().then((s) => setOnline(s.online)).catch(() => setOnline(false));
    } finally { setBusy(false); }
  };

  if (!enabled) return null;
  if (!open) return <FloatButton type="primary" icon={<RobotOutlined />} tooltip="用電小助手" aria-label="開啟用電小助手" onClick={() => setOpen(true)} style={{ insetInlineEnd: 24, insetBlockEnd: 24 }} />;

  return (
    <div role="dialog" aria-label="用電小助手" style={{ position: "fixed", right: 20, bottom: 20, zIndex: 900, width: "min(390px, calc(100vw - 24px))", height: "min(600px, calc(100vh - 76px))",
      display: "flex", flexDirection: "column", background: "#fff", color: "#222", borderRadius: 10, overflow: "hidden", boxShadow: "0 12px 40px rgba(0,20,50,.28)" }}>
      <div style={{ background: "#001529", color: "#fff", padding: "9px 14px", display: "flex", alignItems: "center", gap: 8 }}>
        <RobotOutlined /><b>用電小助手</b>
        <span style={{ fontSize: 12, color: online ? "#95de64" : "#ffa39e" }}>{online ? "可使用" : "目前離線"}</span>
        <Button type="text" size="small" aria-label="關閉" icon={<CloseOutlined />} onClick={() => setOpen(false)} style={{ color: "#fff", marginLeft: "auto" }} />
      </div>

      <div aria-live="polite" style={{ flex: 1, minHeight: 0, overflowY: "auto", padding: 12, background: "#f4f6fb" }}>
        {msgs.length === 0 && (
          <div style={{ fontSize: 13.5, lineHeight: 1.7 }}>
            可以問我增設用電會不會過載、某棟還能加多少,或由哪台變壓器供電。
            <div style={{ display: "grid", gap: 6, marginTop: 10 }}>
              {EXAMPLES.map((q) => <Button key={q} disabled={!online || busy} onClick={() => send(q)} style={{ textAlign: "left", justifyContent: "flex-start" }}>{q}</Button>)}
            </div>
          </div>
        )}
        {msgs.map((m, i) => (
          <div key={m.id} style={{ display: "flex", justifyContent: m.me ? "flex-end" : "flex-start", marginBottom: 10 }}>
            <div style={{ maxWidth: "92%", width: !m.me && m.reply?.rows.length ? "92%" : undefined, padding: "8px 11px", borderRadius: 8, fontSize: 14, lineHeight: 1.55, overflowWrap: "anywhere",
              background: m.me ? "#1677ff" : "#fff", color: m.me ? "#fff" : undefined, border: m.me ? undefined : "1px solid #e6ebf2" }}>
              {m.me ? m.text
                : m.reply ? <Reply r={m.reply} active={i === msgs.length - 1 && !busy} onPick={send} />
                : <span style={{ color: "#cf1322" }}>{m.error}</span>}
            </div>
          </div>
        ))}
        {busy && <div style={{ fontSize: 13, color: "#666" }}><Spin size="small" /> 計算中…</div>}
        <div ref={end} />
      </div>

      <div style={{ padding: 10, borderTop: "1px solid #e6ebf2" }}>
        {!online && <div style={{ fontSize: 12.5, color: "#cf1322", marginBottom: 6 }}>連不到地端模型,請先開啟 Ollama。網站其他功能不受影響。</div>}
        <div style={{ display: "flex", gap: 6 }}>
          <Input value={text} maxLength={300} aria-label="輸入問題" placeholder="例如:B棟加 50 kW 可以嗎?" onChange={(e) => setText(e.target.value)}
            onPressEnter={(e) => { if (!e.nativeEvent.isComposing) send(text); }} />
          <Button type="primary" aria-label="送出" icon={<SendOutlined />} loading={busy} disabled={!text.trim()} onClick={() => send(text)} />
        </div>
      </div>
    </div>
  );
}
