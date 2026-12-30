"""API 回傳用的 DTO (Pydantic)。

契約原則:這些 schema 是前後端的唯一介面,欄位一律用「業務語意」命名,
**絕不出現 pandapower 原始欄位名** (vm_pu / loading_percent / pl_mw / p_mw ...)。
前端拿到 voltage_pu / load_ratio_percent 後,顯示成「電壓」「負載率」等中文標籤。
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


# ---------- 潮流結果 ----------
class BuildingVoltage(BaseModel):
    building_id: str
    building_name: str
    voltage_pu: float


class TransformerLoading(BaseModel):
    transformer_id: str
    transformer_name: str
    capacity_kva: float
    actual_load_kva: float
    load_ratio_percent: float
    power_kw: float = 0.0   # 高壓側實功;負值=逆送 (低壓側微電網往台電送電)


class FeederLoading(BaseModel):
    feeder_id: str
    feeder_name: str
    load_ratio_percent: float


class DerOutput(BaseModel):
    """微電網設備潮流結果。power_kw:發電/放電為正、充電為負。"""
    der_id: str
    kind: str              # pv / ess / gen
    power_kw: float
    in_service: bool = True


class DerAsset(BaseModel):
    """微電網設備清單 (設備查詢「微電網」分頁);power_kw 為基準情境出力。"""
    der_id: str
    name: str
    kind: str              # pv / ess / gen
    site: str
    building: str
    transformer_id: str
    rating_kw: float
    kwp: Optional[float] = None
    energy_kwh: Optional[float] = None
    interface: str = ""
    note: str = ""
    source: str = ""
    power_kw: float = 0.0
    in_service: bool = True


class BusFlow(BaseModel):
    """單一母線潮流:電壓大小/相角 + 注入功率 + 母線分類 (Slack/PV/PQ)。"""
    bus_name: str
    bus_type: str          # Slack(swing,有 ext_grid) / PV(有電壓控制發電機 gen) / PQ(其餘)
    vn_kv: float           # 額定電壓 (11.4 / 0.38 / 0.22)
    vm_pu: float           # 電壓大小 (標么)
    va_degree: float       # 電壓相角 (度)
    p_kw: float            # 母線實功 (pandapower res_bus 慣例:消耗為正、供給為負,故 Slack 受電點為負)
    q_kvar: float          # 母線「淨」無功 (= 負載 Q + 電容 Q;同上慣例)
    load_q_kvar: float = 0.0   # 該母線負載吃掉的無功 (正=消耗);拆解用,讓電容補償現形
    shunt_q_kvar: float = 0.0  # 該母線電容器/電抗器的無功 (負=電容供給、正=電抗吸收)


class PowerFlowResult(BaseModel):
    converged: bool
    status: str = "OK"   # OK / WARNING(電壓或熱越限) / ERROR(孤島或未供電)
    total_load_kw: float
    total_load_kvar: float = 0.0
    system_loss_kw: float
    system_loss_kvar: float = 0.0
    iron_loss_kw: float = 0.0     # 鐵損(變壓器空載/核損,與負載無關,只要通電就存在)
    copper_loss_kw: float = 0.0   # 銅損(線損 + 變壓器負載損,隨負載電流平方變化)
    grid_import_kw: float = 0.0   # 市電(台電)進線實功率
    grid_import_kvar: float = 0.0 # 市電進線無功(進線端,含電容器補償後)
    min_voltage_pu: float
    min_voltage_building_id: Optional[str] = None
    min_voltage_building_name: Optional[str] = None
    max_transformer_load_ratio_percent: float
    max_feeder_load_ratio_percent: float
    transformer_loadings: list[TransformerLoading]
    feeder_loadings: list[FeederLoading]
    building_voltages: list[BuildingVoltage]
    bus_flows: list[BusFlow] = []   # 全母線潮流表 (供電地圖母線潮流分頁)
    der_outputs: list[DerOutput] = []   # 微電網設備出力
    der_generation_kw: float = 0.0      # 微電網發電合計 (太陽能+發電機+儲能放電)


# ---------- Dashboard ----------
class DashboardSummary(BaseModel):
    building_count: int        # 低壓負載點數(含合併負載,目前 40)
    substation_count: int = 0  # 變電站母線數 = 實際供電建築數(北電錶 23)
    transformer_count: int
    feeder_count: int
    vcb_count: int
    total_load_kw: float
    total_load_kvar: float = 0.0
    system_loss_kw: float
    system_loss_kvar: float = 0.0
    grid_import_kw: float = 0.0   # 市電(台電)進線實功率
    grid_import_kvar: float = 0.0 # 市電進線無功(進線端,含電容器補償後)
    min_voltage_pu: float
    max_transformer_load_ratio_percent: float
    max_feeder_load_ratio_percent: float
    status: str = "OK"
    load_basis: str = ""   # 負載基準說明(情境/時點),例:S1 · 2023/03/01 14:00 半尖峰


# ---------- Building / Asset 查詢 ----------
class SupplyPathNode(BaseModel):
    kind: str   # "source" | "vcb" | "transformer" | "feeder" | "building"
    id: str
    name: str
    # 額外資訊(視 kind 而定):饋線=長度/線徑/負載率;變壓器=容量/負載率
    load_ratio_percent: Optional[float] = None
    length_m: Optional[float] = None
    cross_section_mm2: Optional[float] = None
    capacity_kva: Optional[float] = None


class BuildingDetail(BaseModel):
    id: str
    name: str
    estimated_load_kw: float
    power_factor: float
    floor_area_m2: Optional[float] = None   # 樓地板面積 (112年統計表);多負載點共用該棟總面積
    vcb_id: str
    vcb_name: str
    feeder_id: Optional[str] = None
    feeder_name: Optional[str] = None
    transformer_id: str
    transformer_name: str
    transformer_capacity_kva: float
    supply_path: list[SupplyPathNode]
    # 微電網:所屬變壓器低壓母線上的本地電源 (太陽能/儲能/發電機);無則為空
    local_bus: Optional[str] = None            # 匯流點 (變壓器低壓母線),例如 "CD_LV_BUS"
    local_bus_kv: Optional[float] = None
    local_sources: list[DerAsset] = []
    transformer_export_kw: float = 0.0         # 變壓器逆送功率 (>0 = 往台電送電)


class BuildingSummary(BaseModel):
    id: str
    name: str
    floor_area_m2: Optional[float] = None   # 樓地板面積 (112年統計表)
    estimated_load_kw: float
    feeder_name: str
    transformer_name: str


class TransformerDetail(BaseModel):
    id: str
    name: str
    capacity_kva: float
    lv_kv: float
    trafo_type: str
    vcb_id: str
    vcb_name: str
    feeder_id: Optional[str] = None
    feeder_name: Optional[str] = None
    connected_building_count: int
    connected_buildings: list[str]
    total_connected_load_kw: float
    load_ratio_percent: Optional[float] = None
    meter_source: Optional[str] = None     # 對應 EMS 電錶 (有逐台電錶對應的電網,如南電錶)


class VcbDetail(BaseModel):
    id: str
    name: str
    feeder_count: int
    transformer_count: int
    transformers: list[str]
    connected_building_count: int
    total_connected_load_kw: float


class FeederDetail(BaseModel):
    id: str
    name: str
    vcb_id: str
    vcb_name: str
    length_m: float
    length_estimated: bool = True            # 長度為推估值(實際佈線長度未量測)
    cross_section_mm2: Optional[float] = None
    resistance_ohm: Optional[float] = None   # 整段 R (Ω),依線徑單位阻抗 × 長度推算
    reactance_ohm: Optional[float] = None    # 整段 X (Ω)
    overloaded: bool = False
    transformer_count: int
    transformers: list[str]
    connected_building_count: int
    connected_buildings: list[str]
    total_connected_load_kw: float
    load_ratio_percent: Optional[float] = None


# ---------- 變壓器規格明細 (原始銘牌/實測資料,供營繕組核對) ----------
# 忠實呈現「各站變壓器規格容量資料.xlsx」,不對應潮流模型。
class TransformerSpec(BaseModel):
    seq: str                              # 序號
    building: str                         # 建築物名稱
    tag: str                              # 變壓器編號 (TR-n)
    brand: str = ""                       # 廠牌
    year: str = ""                        # 製造年份
    capacity_kva: Optional[int] = None    # 變壓器容量
    trafo_type: str = ""                  # 變壓器型式 (油式/乾式)
    hv_kv: str = ""                        # 一次側額定電壓
    lv_v: str = ""                         # 二次側額定電壓 (線/相)
    circuit: str = ""                     # 迴路名稱
    load_desc: str = ""                   # 負載概述
    efficiency: Optional[float] = None    # 效率 η
    temperature_c: Optional[float] = None # 變壓器溫度 (°C)
    hv_actual_kv: str = ""                # 一次側實際電壓
    lv_actual_v: str = ""                 # 二次側實際電壓
    load_current_a: Optional[float] = None  # 負載電流 (A)
    power_factor: Optional[float] = None  # 功因
    avg_load_kw: Optional[float] = None   # 平均負載 (kW)
    load_ratio_percent: Optional[float] = None  # 負載率 (%)
    pf_regulator: str = ""                # 功因自動調整器
    capacitor_kvar: Optional[float] = None  # 裝置電容器量


# ---------- 決策樹行事曆用電分析 ----------
class TreeNode(BaseModel):
    id: int
    edge: str                     # 從父節點到此的分支文字 (例:「上課日」「非上課日」)
    split: Optional[str] = None   # 本節點的判斷問題;葉節點為 None
    value_kw: float               # 此節點日子的平均 (kW)
    samples: int                  # 天數
    diff_pct: float               # 相對全期平均 (%)
    children: list["TreeNode"] = []


class TreeRule(BaseModel):
    leaf_id: int
    conditions: list[str]
    value_kw: float
    samples: int
    diff_pct: float


class TreeImportance(BaseModel):
    feature: str
    label: str
    importance: float


class TreeMetric(BaseModel):
    model: str
    r2: float
    mae_kw: float
    mape_pct: float


class TreeDay(BaseModel):
    date: str
    actual_kw: float
    fitted_kw: float              # 全資料擬合 (規則值)
    cv_pred_kw: float             # 時間切塊交叉驗證預測
    leaf_id: int
    tags: list[str]


class CalendarEffect(BaseModel):
    event: str
    n_days: int
    n_reference_days: int
    event_kw: float
    reference_kw: float
    total_pct: Optional[float] = None
    feeder_pct: dict[str, Optional[float]]


class TreeCalendarInfo(BaseModel):
    confirmed: bool               # False = 行事曆日期暫定
    semester_start: str
    midterm_week: list[str]
    final_week: list[str]
    semester_end: str


class TreeFeederOption(BaseModel):
    feeder: str                   # total 或 VCBx
    name: str


class TreeAnalysis(BaseModel):
    target: str
    target_label: str
    series: str
    series_name: str
    max_depth: int
    use_semweek: bool
    period_start: str
    period_end: str
    n_days: int
    overall_kw: float
    tree: TreeNode
    rules: list[TreeRule]
    importances: list[TreeImportance]
    metrics: list[TreeMetric]
    days: list[TreeDay]
    effects: list[CalendarEffect]
    calendar: TreeCalendarInfo
    feeders: list[TreeFeederOption]  # 可選序列 (全校 + 各饋線,含名稱)
    source: str


# ---------- EUI 用電強度 (營繕組節能) ----------
class BuildingEUI(BaseModel):
    letter: str
    name: str
    floor_area_m2: float
    load_kw: float                # 現況負載(分配年用電量依據)
    annual_kwh: float             # 估算年用電量
    eui: float                    # kWh/m²·年
    area_reliable: bool = True    # False=面積偏小,EUI 易受分母放大,僅供參考


class EUIReport(BaseModel):
    year: int
    campus_eui: float             # 全校 EUI
    campus_annual_kwh: float
    total_floor_area_m2: float
    benchmark: float              # 參考基準 kWh/m²·年(全國大專參考,可校正)
    buildings: list[BuildingEUI]  # 依 EUI 降冪
    period: Optional[str] = None  # 統計期間說明 (如「2022-10-01 ~ 2023-09-30」)
    method_note: Optional[str] = None  # 計算方式說明 (前端顯示於頁尾)


# ---------- 設備汰換風險排序 (營繕組資本門) ----------
class RiskFactor(BaseModel):
    name: str          # 屆齡 / 負載 / 溫度 / 效率
    detail: str        # 顯示文字,例:屆齡 30 年(1996)
    score: float       # 0-100 該因子風險分數
    weight: float      # 權重


class TransformerRisk(BaseModel):
    tag: str
    building: str = ""
    brand: str = ""
    year: str = ""
    age_years: Optional[int] = None
    capacity_kva: Optional[int] = None
    trafo_type: str = ""
    load_ratio_percent: Optional[float] = None
    temperature_c: Optional[float] = None
    efficiency: Optional[float] = None
    risk_score: float          # 0-100 綜合風險
    risk_level: str            # 高 / 中 / 低
    factors: list[RiskFactor]
    reason: str                # 主要風險因子 + 建議行動


# ---------- 設備汰換 投資回收 (營繕組資本門效益) ----------
class ReplacementEconomics(BaseModel):
    """單台變壓器:換新成本 vs 換高效機年省電費 → 回收年限。"""
    tag: str
    building: str = ""
    capacity_kva: Optional[int] = None
    trafo_type: str = ""
    age_years: Optional[int] = None
    load_ratio_percent: Optional[float] = None
    risk_level: str            # 高 / 中 / 低 (沿用風險排序)
    risk_score: float
    capex_nt: float            # 換新成本 = 容量 × 單價 × 型式係數
    annual_saving_kwh: float   # 年損耗節省度數 (舊機 vs 新高效機)
    annual_saving_nt: float    # 年省電費 = 節省度數 × 電價
    payback_years: Optional[float] = None   # 回收年限 = 成本 / 年省;節省≤0 時為 None


class ReplacementEconomicsReport(BaseModel):
    unit_price_nt_per_kva: float       # 換新單價假設
    energy_price_nt_per_kwh: float     # 電價假設 (損耗全年計)
    loss_note: str                     # 損耗模型假設說明
    items: list[ReplacementEconomics]  # 依回收年限升冪 (最划算在前)
    # 高風險群彙總 (供資本門總額編列)
    high_risk_count: int
    high_risk_capex_nt: float
    high_risk_annual_saving_nt: float
    high_risk_blended_payback_years: Optional[float]


# ---------- Topology (React Flow) ----------
class TopologyNode(BaseModel):
    id: str
    kind: str   # "source" | "vcb" | "transformer" | "feeder" | "building"
    label: str


class TopologyEdge(BaseModel):
    id: str
    source: str
    target: str


class TopologyGraph(BaseModel):
    nodes: list[TopologyNode]
    edges: list[TopologyEdge]


# ---------- Scenario ----------
class BuildingLoadOverride(BaseModel):
    building_id: str
    load_kw: float


class DerAddition(BaseModel):
    """what-if 新增分散式電源,接在指定變壓器二次側 (低壓) 母線。
    pv:發電 kW (≥0);ess:正 = 放電、負 = 充電。單一時刻功率,不檢查儲能電量 (kWh)。"""
    kind: Literal["pv", "ess"]
    transformer_id: str
    p_kw: float = Field(ge=-5000, le=5000)


class ScenarioRequest(BaseModel):
    """所有欄位皆可選,未填者沿用 base。"""
    ders: Optional[list[DerAddition]] = None                   # 新增太陽能 / 儲能
    building_loads: Optional[list[BuildingLoadOverride]] = None
    total_load_kw: Optional[float] = None          # 設定總負載,依 base 比例分配到各棟
    transformer_capacities: Optional[dict[str, float]] = None  # {transformer_id: kVA}
    feeder_lengths: Optional[dict[str, float]] = None          # {feeder_id: m}


class ScenarioComparison(BaseModel):
    base: PowerFlowResult
    scenario: PowerFlowResult


# ---------- 規劃模擬:新增建物(what-if,接法 A = 自受電匯流排新拉一路獨立饋線) ----------
class PlanTransformerIn(BaseModel):
    capacity_kva: float
    lv_voltage: float = 0.38    # 低壓側 kV (0.22 / 0.38)
    load_kw: float = 0.0
    pf: float = 0.9


class PlanBuildingIn(BaseModel):
    id: str
    name: str
    cable_length_m: float = 100.0
    cross_section_mm2: Optional[int] = None   # 進站電纜線徑;未填用預設饋線規格
    transformers: list[PlanTransformerIn] = []


class PlanSimulateRequest(BaseModel):
    buildings: list[PlanBuildingIn]


class PlanBuildingLoading(BaseModel):
    id: str
    name: str
    load_ratio_percent: float   # 該棟最大變壓器負載率(供地圖以熱力色階上色)
    voltage_pu: float           # 該棟最低低壓母線電壓 pu(隨負載/電纜長度變化)


class PlanSimulateResult(BaseModel):
    base: PowerFlowResult
    scenario: PowerFlowResult
    added_transformers: list[TransformerLoading] = []   # 新增建物各變壓器負載率
    added_feeders: list[FeederLoading] = []             # 新增建物進站電纜負載率
    building_loadings: list[PlanBuildingLoading] = []   # 每棟(id→負載率),供地圖上色
    warnings: list[str] = []                             # 額定護欄:過載/低壓白話警告


# 模擬時間點:用 XGBoost 預測該時刻各饋線負載後模擬
class DemandStatus(BaseModel):
    """現況需量 vs 契約容量。需量取市電(台電)進線實功率。"""
    current_demand_kw: float
    contract_capacity_kw: float
    demand_charge_nt_per_kw: float
    utilization_percent: float            # 需量 / 契約 × 100
    headroom_kw: float                    # 契約 - 需量 (可為負 = 已超約)
    status: str = "OK"                    # OK / WARNING(接近) / EXCEED(超約)
    load_basis: str = ""                  # 現況需量的負載基準說明


class FeederDemand(BaseModel):
    feeder_id: str
    feeder_name: str
    demand_kw: float


class HourlyDemand(BaseModel):
    hour: int                             # 0~23
    demand_kw: float                      # 預測
    actual_kw: Optional[float] = None     # EMS 實測 (資料期內才有,供預測vs實際比較)
    feeders: list[FeederDemand] = []      # 該小時各饋線需量 (降冪),供逐時查詢


class ShedSuggestion(BaseModel):
    """為回到契約容量內,建議於尖峰時段調控/卸載的饋線。"""
    feeder_id: str
    feeder_name: str
    shed_kw: float                        # 該饋線尖峰時段需量
    cumulative_kw: float                  # 累計可削減量 (含本條)


class DemandForecast(BaseModel):
    """某日逐時需量預測 (XGBoost) 與超約評估。"""
    date: str                             # "YYYY-MM-DD"
    contract_capacity_kw: float
    demand_charge_nt_per_kw: float
    hourly: list[HourlyDemand]
    peak_kw: float
    peak_hour: int                        # 尖峰小時 0~23
    overshoot_kw: float                   # max(0, 尖峰 - 契約)
    penalty_nt: float                     # 估算單月超約罰款
    status: str = "OK"                    # OK / WARNING / EXCEED
    peak_feeders: list[FeederDemand]      # 尖峰時刻各饋線需量 (降冪)
    shed_suggestions: list[ShedSuggestion]
    # 預測 vs 實際 (資料期內才有;未來日期為 None)
    actual_peak_kw: Optional[float] = None
    mae_kw: Optional[float] = None        # 當日逐時平均絕對誤差
    mape_pct: Optional[float] = None      # 當日逐時 MAPE


# ---------- 契約容量最佳化 (營繕組殺手功能) ----------
class MeasuredMonthPeak(BaseModel):
    """EMS 實測:某月最高需量 + 對現況契約的單月超約罰款 (純實測,零外推)。"""
    month: str                            # "2023-06"
    peak_kw: float
    overshoot_kw: float                   # max(0, 實測尖峰 - 現況契約)
    penalty_nt: float                     # 該月實測超約罰款 (2/3 倍級距)


class ContractCurvePoint(BaseModel):
    """年成本曲線一點:某候選契約容量下的基本電費 / 罰款 / 總成本。"""
    contract_kw: float
    basic_nt: float                       # 基本電費 = 契約 × 單價 × 12 月
    penalty_nt: float                     # 全年超約罰款 (依假設月尖峰)
    total_nt: float                       # 年總成本 = 基本 + 罰款


class ContractOptimization(BaseModel):
    """掃契約容量求「基本電費 + 全年超約罰款」最小的最佳契約與全年估省。"""
    rate_nt_per_kw: float                 # 採用的基本電費單價
    high_months: int                      # 假設:全年高需量月數
    offseason_ratio: float                # 假設:離峰季尖峰 / 夏季尖峰
    summer_peak_kw: float                 # 尖峰錨點 (EMS 實測月最高需量)
    measured: list[MeasuredMonthPeak]     # 實測各月尖峰 + 罰款 (零外推)
    current_contract_kw: float
    current_annual_nt: float              # 現況契約年總成本
    current_penalty_nt: float             # 現況契約全年超約罰款
    recommended_contract_kw: float        # 最佳契約
    recommended_annual_nt: float          # 最佳契約年總成本
    recommended_penalty_nt: float
    annual_savings_nt: float              # 純調契約的全年估省 = 現況 - 最佳
    peakshave_savings_nt: float           # 削峰至契約內可省 (= 現況全年超約罰款)
    curve: list[ContractCurvePoint]       # 年成本 vs 契約容量曲線
    note: str                             # 資料/假設說明


# ---------- 訪客統計 ----------
class DailyVisit(BaseModel):
    day: str          # YYYY-MM-DD
    visits: int       # 當日拜訪次數
    people: int       # 當日不重複訪客數


class VisitStats(BaseModel):
    today_visits: int
    today_people: int
    total_visits: int
    total_people: int
    since: Optional[str] = None      # 起始統計日
    daily: list[DailyVisit] = []     # 近 N 天逐日


class RecentVisit(BaseModel):
    ts: str                          # 時間
    ip: Optional[str] = None         # 來源 IP(個資,僅登入後可見)
    visitor_id: str


# ---------- 使用者回饋(評分 + 留言)----------
class FeedbackIn(BaseModel):
    visitor_id: str = "anon"
    rating: int                      # 1–5 星
    comment: str = ""
    role: str = ""                   # 選填身分:營繕組/總務處/長官/老師/訪客


class MyFeedback(BaseModel):
    rating: int
    comment: str = ""
    role: str = ""


class FeedbackItem(BaseModel):
    rating: int
    comment: str = ""
    role: str = ""
    ts: str
    visitor_id: str
    ip: Optional[str] = None         # 個資,僅登入後可見


class FeedbackList(BaseModel):
    count: int
    average: float
    items: list[FeedbackItem] = []


class FeedbackResult(BaseModel):
    ok: bool
    average: float
    count: int


# ---------- 時間電價 月電費試算 ----------
class TariffRates(BaseModel):
    """台電高壓三段式時間電價費率 (可編輯)。非夏月無尖峰,故無 nonsummer_peak。"""
    summer_peak_kwh: float                # 夏月尖峰  NT$/kWh
    summer_midpeak_kwh: float             # 夏月半尖峰
    summer_offpeak_kwh: float             # 夏月離峰
    nonsummer_midpeak_kwh: float          # 非夏月半尖峰
    nonsummer_offpeak_kwh: float          # 非夏月離峰
    basic_summer_kw: float                # 夏月經常契約基本電費 NT$/kW/月
    basic_nonsummer_kw: float             # 非夏月經常契約基本電費


class TariffInfo(BaseModel):
    """預設費率 + 時段窗格說明,供前端預填可編輯表單。"""
    rates: TariffRates
    window_note: str


class BillRequest(BaseModel):
    month: str                            # "YYYY-MM"
    contract_capacity_kw: float
    rates: Optional[TariffRates] = None   # 未給用 demand_config 預設


class BillPeriodLine(BaseModel):
    period: str                           # 尖峰/半尖峰/離峰
    kwh: float                            # 該時段預測度數
    rate: float                           # NT$/kWh
    charge: float                         # NT$ = kwh × rate
    peak_kw: float                        # 該時段最高需量 (kW)


class MonthlyBill(BaseModel):
    month: str
    season: str                           # 夏月 / 非夏月
    contract_capacity_kw: float
    energy_lines: list[BillPeriodLine]    # 各時段流動電費
    energy_charge: float                  # 流動電費合計
    basic_rate: float                     # 採用的基本電費單價 NT$/kW
    basic_charge: float                   # 基本電費 = 契約 × 單價
    peak_kw: float                        # 全月預測最高需量
    overshoot_kw: float                   # max(0, 尖峰需量 - 契約)
    overshoot_penalty: float              # 超約罰款 (2/3 倍級距)
    total: float                          # 月電費合計
    window_note: str


# ---------- 單線圖 ⇄ EMS 電錶對應 (南電錶) ----------
class MeterMappingRow(BaseModel):
    vcb: str
    vcb_name: str
    transformer: str
    capacity_kva: float
    meters: list[str]              # Excel 原始欄名
    method: str                    # direct / split / scaled / fallback
    note: str
    excel_kw: Optional[float] = None   # 各站變壓器規格容量資料.xlsx 平均負載
    base_kw: float                 # 平台基準時刻 (全期系統尖峰) 實測
    mean_kw: float
    p95_kw: float
    max_kw: float
    coverage_pct: float


class MeterReport(BaseModel):
    base_timestamp: str
    rows: list[MeterMappingRow]
    quality: dict


# ---------- 用電小助手 (本機展示版) ----------
class AssistantContext(BaseModel):
    """上一輪對話的狀態;由前端原樣帶回,後端不保存對話。"""
    pending: Optional[str] = Field(None, max_length=700)            # 還缺資訊的問題;補答後合併成一句重新理解
    awaiting: Optional[Literal["building", "kw", "kva"]] = None    # 正在等使用者補哪一項
    building: Optional[str] = Field(None, max_length=60)            # 上一題談的負載點 (供「那加 100kW 呢」)


class AssistantRequest(BaseModel):
    message: str = Field(min_length=1, max_length=400)
    context: Optional[AssistantContext] = None


class AssistantOption(BaseModel):
    label: str
    message: str             # 點選後送出的完整問題


class AssistantRow(BaseModel):
    label: str
    value: str


class AssistantLink(BaseModel):
    path: str                # 前端路由
    label: str


class AssistantReply(BaseModel):
    kind: Literal["result", "info", "ask", "help"]
    intent: str = "other"
    level: Optional[Literal["ok", "warn", "bad", "info"]] = None   # 結論等級:由程式依門檻判定
    understood: Optional[str] = None   # 我的理解 (供使用者核對)
    title: str
    text: str = ""
    rows: list[AssistantRow] = []
    notes: list[str] = []
    options: list[AssistantOption] = []
    link: Optional[AssistantLink] = None
    context: Optional[AssistantContext] = None


class AssistantStatus(BaseModel):
    enabled: bool
    online: bool
