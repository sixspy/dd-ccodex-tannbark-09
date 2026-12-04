const ViewDashboard = {
  emits: ["msg"],
  data() {
    return { stats: {}, meta: null, gate: { items: [], drums: [] } };
  },
  async mounted() {
    await this.reload();
  },
  methods: {
    async reload() {
      try {
        const [d, m, g] = await Promise.all([
          BarkApi.dashboard(),
          BarkApi.meta(),
          BarkApi.dyeOverview().catch(() => ({ items: [], drums: [] })),
        ]);
        this.stats = d.data || {};
        this.meta = m;
        this.gate = g || { items: [], drums: [] };
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
  },
  template: `
  <div>
    <div class="flow-chain">
      <span>生皮入池</span><span class="sep">→</span>
      <span>浸酸测值</span><span class="sep">→</span>
      <span>鞣液封存</span><span class="sep">→</span>
      <span>鞣制结批</span><span class="sep">→</span>
      <span>厚度检选</span><span class="sep">→</span>
      <span>成革库位</span><span class="sep">→</span>
      <span>裁样发运</span>
    </div>
    <div class="flow-chain">
      <span style="color:#c4a574">壬班支线 tannbark-09：</span>
      <span>蓝皮秤重联检</span><span class="sep">→</span>
      <span>秤重开鼓锁</span><span class="sep">→</span>
      <span>染色开鼓正式栏</span>
      <span style="color:#b85c4a">（缺已过秤蓝皮联检禁止开鼓）</span>
    </div>
    <div class="panel">
      <h3>台账概览</h3>
      <div class="stat-grid">
        <div class="stat-card"><div class="num">{{ stats.hide_lots || 0 }}</div><div class="lbl">生皮批次</div></div>
        <div class="stat-card"><div class="num">{{ stats.pools || 0 }}</div><div class="lbl">入池单</div></div>
        <div class="stat-card"><div class="num">{{ stats.sealed_recipes || 0 }}</div><div class="lbl">已封存配方</div></div>
        <div class="stat-card"><div class="num">{{ stats.formal_batches || 0 }}</div><div class="lbl">正式结批</div></div>
        <div class="stat-card"><div class="num">{{ stats.passed_gauge || 0 }}</div><div class="lbl">合格检厚</div></div>
        <div class="stat-card"><div class="num">{{ stats.blue_skins || 0 }}</div><div class="lbl">蓝皮台账</div></div>
        <div class="stat-card"><div class="num">{{ stats.passed_weighs || 0 }}</div><div class="lbl">已过秤联检</div></div>
        <div class="stat-card"><div class="num">{{ stats.dye_drums || 0 }}</div><div class="lbl">染色开鼓</div></div>
        <div class="stat-card"><div class="num" :style="{ color: (stats.rogue_dye_opens||0) ? '#d98b7a' : '' }">{{ stats.rogue_dye_opens || 0 }}</div><div class="lbl">事故挂账(缺联检开鼓)</div></div>
        <div class="stat-card"><div class="num">{{ stats.cut_orders || 0 }}</div><div class="lbl">发运单</div></div>
      </div>
      <button class="btn" style="margin-top:12px" @click="reload">刷新</button>
    </div>
    <div class="panel">
      <h3>染色开鼓闸口总览（与秤重页/染色页同读 /api/dye/overview）</h3>
      <table class="data">
        <thead><tr><th>蓝皮号</th><th>班次</th><th>秤重联检</th><th>判定</th><th>闸口</th><th>说明</th></tr></thead>
        <tbody>
          <tr v-for="r in gate.items" :key="r.skin_id">
            <td>{{ r.skin_code }}</td>
            <td>{{ r.shift }}</td>
            <td>{{ r.weigh_code || '—' }}</td>
            <td><span v-if="r.weigh_id" class="tag" :class="r.pass_flag ? 'ok' : 'bad'">{{ r.verdict }}</span><span v-else class="tag wait">缺秤重</span></td>
            <td><span class="tag" :class="r.openable ? 'ok' : 'bad'">{{ r.openable ? '可开' : (r.anomaly ? '事故挂账' : '禁开') }}</span></td>
            <td style="font-size:0.8rem">{{ r.reason }}</td>
          </tr>
          <tr v-if="!gate.items.length"><td colspan="6" style="color:#8a9468">暂无蓝皮秤重数据，先到「蓝皮秤重」页登记。</td></tr>
        </tbody>
      </table>
    </div>
    <div class="panel" v-if="meta">
      <h3>系统元信息</h3>
      <p style="font-size:0.88rem;line-height:1.7;color:#e8dcc8">
        {{ meta.name }} · {{ meta.domain }} / {{ meta.subdomain }}<br/>
        端口 {{ meta.port }} · 不变量：{{ (meta.invariants||[]).join('；') }}
      </p>
    </div>
  </div>
  `,
};