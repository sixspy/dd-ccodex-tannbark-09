const ViewDye = {
  props: { canWrite: Boolean },
  emits: ["msg"],
  data() {
    return {
      gates: [],
      drums: [],
      form: {
        drum_code: "",
        weigh_id: null,
        drum_no: "DYE-DRUM-03",
        shift: "壬班",
        note: "",
      },
    };
  },
  async mounted() {
    await this.reload();
  },
  methods: {
    async reload() {
      try {
        const ov = await BarkApi.dyeOverview();
        this.gates = ov.items || [];
        this.drums = ov.drums || [];
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async submit() {
      if (!this.form.weigh_id) {
        this.$emit("msg", "请先在闸口表选择一张『已过秤』蓝皮联检单");
        return;
      }
      const code = (this.form.drum_code || "").trim() || `DRM-${Date.now().toString().slice(-8)}`;
      try {
        await BarkApi.dyeOpen({
          drum_code: code,
          weigh_id: Number(this.form.weigh_id),
          drum_no: this.form.drum_no,
          shift: this.form.shift,
          note: this.form.note,
        });
        this.$emit("msg", `染色开鼓已登记（${code}）：开鼓号挂已过秤蓝皮联检外键`);
        this.form.drum_code = "";
        this.form.weigh_id = null;
        this.form.note = "";
        await this.reload();
      } catch (e) {
        // 缺联检/未过/秤重开鼓锁争用失败都在这里原样落给工段长
        this.$emit("msg", e.message);
        await this.reload();
      }
    },
    async openFor(row) {
      if (!row.openable || !row.gate_weigh_id) {
        this.$emit("msg", row.reason || "该蓝皮缺秤重联检，禁止开鼓");
        return;
      }
      this.form.weigh_id = row.gate_weigh_id;
      this.form.shift = row.shift || "壬班";
      this.form.drum_code = `DRM-${(row.skin_code || "BLUE").replace(/^BLUE-/, "")}-${Date.now().toString().slice(-6)}`;
      await this.submit();
    },
  },
  template: `
  <div>
    <div class="panel">
      <h3>染色开鼓闸口（tannbark-09 · 壬班）</h3>
      <p style="font-size:0.82rem;color:#c4a574">
        主闸链路：染色开鼓缺蓝皮秤重联检即拒。绿灯『可开』只由服务端按
        pass_flag=1 且未占用的秤重联检单计算（openable）；缺秤重/联检未过一律红标禁开，
        事故行（已开鼓但联检未过）挂『事故挂账』红标。并发双请求由「秤重开鼓锁」仲裁，只许一成。
      </p>
      <div class="row" style="margin-bottom:10px">
        <span class="tag ok">绿 · 可开：服务端 openable=true（挂已过秤联检）</span>
        <span class="tag bad">红 · 禁开：缺秤重 / 联检未过 / 事故挂账（开鼓按钮禁用）</span>
        <span class="tag wait">黄 · 待秤重：尚无联检记录</span>
      </div>
      <table class="data" data-testid="dye-gate-table">
        <thead><tr>
          <th>蓝皮号</th><th>班次</th><th>最新秤重联检</th><th>联检判定</th>
          <th>闸口结论</th><th>原因</th><th>正式开鼓</th><th>操作</th>
        </tr></thead>
        <tbody>
          <tr v-for="row in gates" :key="row.skin_id"
              :data-testid="'dye-gate-row-' + row.skin_code"
              :data-openable="row.openable ? 'true' : 'false'">
            <td>{{ row.skin_code }}</td>
            <td>{{ row.shift }}</td>
            <td>{{ row.weigh_code || '—' }}<span v-if="row.weight_kg" style="color:#8a9468">（{{ row.weight_kg }}kg）</span></td>
            <td>
              <span v-if="row.weigh_id" class="tag" :class="row.pass_flag ? 'ok' : 'bad'">
                {{ row.verdict }}
              </span>
              <span v-else class="tag wait">缺秤重</span>
            </td>
            <td>
              <span class="tag" :class="row.openable ? 'ok' : 'bad'"
                    :data-testid="'dye-gate-tag-' + row.skin_code">
                {{ row.openable ? '可开' : (row.anomaly ? '事故挂账' : '禁开') }}
              </span>
            </td>
            <td style="font-size:0.8rem" :style="{ color: row.openable ? '#9fc7a8' : '#d98b7a' }">{{ row.reason }}</td>
            <td>
              <span v-if="row.drum">{{ row.drum.drum_code }}</span>
              <span v-else>—</span>
            </td>
            <td>
              <button class="btn"
                      :disabled="!row.openable"
                      :data-testid="'dye-open-btn-' + row.skin_code"
                      @click="openFor(row)">开染色鼓</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="panel" v-if="canWrite">
      <h3>登记染色开鼓（必须选已过秤联检单）</h3>
      <div class="row">
        <label>开鼓号<input v-model="form.drum_code" placeholder="留空自动生成 DRM-..."/></label>
        <label>已过秤蓝皮联检
          <select v-model="form.weigh_id" data-testid="dye-weigh-select">
            <option :value="null">选择可开蓝皮</option>
            <option v-for="row in gates.filter(g => g.openable)" :key="row.skin_id"
                    :value="row.gate_weigh_id">
              {{ row.skin_code }} · {{ row.weigh_code }}（{{ row.verdict }}）
            </option>
          </select>
        </label>
        <label>转鼓编号<input v-model="form.drum_no"/></label>
        <label>班次
          <select v-model="form.shift">
            <option value="壬班">壬班</option>
            <option value="甲班">甲班</option>
            <option value="乙班">乙班</option>
          </select>
        </label>
        <button class="btn" data-testid="dye-submit" @click="submit">正式开鼓</button>
      </div>
      <div class="row">
        <label style="min-width:320px;flex:1">备注<input v-model="form.note"/></label>
      </div>
    </div>

    <div class="panel">
      <h3>正式染色开鼓栏（dye_drum_opens · 外键挂秤重联检）</h3>
      <table class="data" data-testid="dye-drums-table">
        <thead><tr>
          <th>开鼓号</th><th>转鼓</th><th>挂接联检单</th><th>联检结论</th>
          <th>蓝皮</th><th>班次</th><th>操作人</th><th>开鼓时间</th><th>状态</th>
        </tr></thead>
        <tbody>
          <tr v-for="d in drums" :key="d.id" :data-testid="'dye-drum-row-' + d.drum_code">
            <td>{{ d.drum_code }}</td>
            <td>{{ d.drum_no || '—' }}</td>
            <td>{{ d.weigh_code }} <span style="color:#8a9468">#{{ d.weigh_id }}</span></td>
            <td><span class="tag" :class="d.weigh_pass_flag ? 'ok' : 'bad'">{{ d.weigh_verdict }}</span></td>
            <td>{{ d.skin_code }}</td>
            <td>{{ d.shift }}</td>
            <td>{{ d.operator }}</td>
            <td>{{ d.opened_at }}</td>
            <td><span class="tag ok">{{ d.status }}</span></td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
  `,
};
