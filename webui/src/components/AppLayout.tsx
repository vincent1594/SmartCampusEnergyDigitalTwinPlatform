import {
  AlertOutlined, ApartmentOutlined, AppstoreOutlined, BarChartOutlined, DashboardOutlined,
  DownOutlined, EnvironmentOutlined, FileTextOutlined, FundProjectionScreenOutlined,
  HomeOutlined, RobotOutlined, SafetyCertificateOutlined, ThunderboltOutlined, UserOutlined,
} from "@ant-design/icons";
import { Button, Layout, Menu, Popover, Space, message } from "antd";
import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import type { ReactNode } from "react";
import { api } from "../api/client";
import { asset } from "../lib/asset";
import AccountPanel from "./AccountPanel";
import AssistantChat from "./AssistantChat";

const { Header, Content } = Layout;

const topNav = [
  { key: "/", label: "校園總覽" },
  { key: "/assets", label: "設備查詢" },
  { key: "/scenario", label: "規劃模擬" },
  { key: "/demand", label: "能源管理" },
  { key: "/tree", label: "決策樹分析" },
  { key: "/alarms", label: "告警紀錄" },
  { key: "/report", label: "報表匯出" },
  { key: "/verify", label: "驗證中心" },
];

const topIcon: Record<string, ReactNode> = {
  "/": <DashboardOutlined />, "/map": <EnvironmentOutlined />, "/buildings": <HomeOutlined />,
  "/assets": <AppstoreOutlined />, "/scenario": <FundProjectionScreenOutlined />,
  "/demand": <ThunderboltOutlined />, "/eui": <BarChartOutlined />,
  "/tree": <ApartmentOutlined />, "/alarms": <AlertOutlined />, "/report": <FileTextOutlined />,
  "/verify": <SafetyCertificateOutlined />,
};

export default function AppLayout({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const topSelected = topNav.find((i) => i.key === pathname)?.key ?? "/";

  // 用電小助手:後端未啟用 (線上部署) 時按鈕不出現
  const [assistant, setAssistant] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  useEffect(() => { api.assistantStatus().then((s) => setAssistant(s.enabled)).catch(() => undefined); }, []);

  // 冷啟動提示:後端閒置會休眠,首次喚醒約 30–60 秒。慢於 3.5s 才顯示「喚醒中」提示,回應即消。
  useEffect(() => {
    let done = false;
    let hide: (() => void) | undefined;
    const t = setTimeout(() => {
      if (!done) hide = message.loading("伺服器喚醒中,免費方案首次開啟約需 30–60 秒…", 0);
    }, 3500);
    api.health().catch(() => undefined).finally(() => { done = true; clearTimeout(t); hide?.(); });
  }, []);

  return (
    <Layout style={{ height: "100vh" }}>
      <Header style={{ background: "linear-gradient(180deg, #002235 0%, #001529 100%)", paddingInline: 20, height: 44, lineHeight: "44px", display: "flex", alignItems: "center",
        boxShadow: "inset 0 -1px 0 rgba(54,209,255,0.18), 0 2px 10px rgba(0,0,0,0.20)" }}>
        <img src={asset("stust-wordmark-light.png")} alt="南臺科技大學" title="回首頁(重新整理)" onClick={() => { window.location.href = import.meta.env.BASE_URL; }}
          style={{ height: 30, display: "block", cursor: "pointer" }} />
        <Menu theme="dark" mode="horizontal" selectedKeys={[topSelected]} onClick={({ key }) => navigate(key)}
          items={topNav.map((i) => ({ key: i.key, icon: topIcon[i.key], label: i.label }))}
          style={{ flex: 1, minWidth: 0, background: "transparent", borderBottom: "none", marginInlineStart: 113 }} />
        <Space size={18} style={{ color: "#fff" }}>
          {assistant && <Button size="small" type="primary" icon={<RobotOutlined />} aria-expanded={chatOpen} onClick={() => setChatOpen((v) => !v)}>用電小助手</Button>}
          <a onClick={() => { localStorage.removeItem("bg_intro_date"); window.location.reload(); }}
            style={{ color: "rgba(255,255,255,0.65)", fontSize: 12 }} title="重新播放通電序列開場">重看開場</a>
          <Popover trigger="click" placement="bottomRight" content={<AccountPanel />} destroyTooltipOnHide>
            <span style={{ cursor: "pointer", display: "inline-flex", alignItems: "center", gap: 6 }} title="帳號 / 訪客統計">
              <UserOutlined /><span>總務處</span><DownOutlined style={{ fontSize: 10, opacity: 0.7 }} />
            </span>
          </Popover>
        </Space>
      </Header>

      <div style={{ flex: 1, minHeight: 0, display: "flex" }}>
        <Content style={{ margin: 10, flex: 1, minWidth: 0, minHeight: 0, overflow: "auto" }}>
          {children}
        </Content>
        <AssistantChat open={chatOpen} onClose={() => setChatOpen(false)} />
      </div>
    </Layout>
  );
}
