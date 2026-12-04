const ViewWeigh = {
  props: { canWrite: Boolean },
  emits: ["msg"],
  data() {
    return {
      skins: [],
      records: [],
      form: {
        weigh_code: "",
        skin_code: "",
        shift: "壬班",
        weight_kg: 90,
        inspect_pass: true,
        weigher: "",
        inspector: "",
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
        const [s, w] = await Promise.all([BarkApi.blueSkins(), BarkApi.weighRecords()]);
        this.skins = s.items || [];
        this.records = w.items || [];
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async record() {
      try {
        await BarkApi.weighRecord({
          ...this.form,
          weight_kg: Number(this.form.weight_kg),
        });
        this.$emit("msg", "蓝皮秤重联检已登记");
        this.form.weigh_code = "";
        this.form.note = "";
        await this.reload();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
  },
  template: `
  <div>
    <div class="panel">
      <h3>蓝皮秤重联检（tannbark-09 · 壬班夜检起手页）</h3>
      <p style="font-size:0.82rem;color:#c4a574">
        口径：蓝皮须秤重 + 皮面联检双合格（pass_flag=1）才允许在「染色开鼓」页挂单开鼓；
        联检未过或缺记录的蓝皮，染色页一律不得显示可开绿灯。
      </p>
      <table class="data" data-testid="weigh-records-table">
        <thead><tr>
          <th>联检单号</th><th>蓝皮号</th><th>班次</th><th>秤重kg</th>
          <th>联检结论</th><th>判定</th><th>未过原因</th><th>秤重/联检</th>
        </tr></thead>
        <tbody>
          <tr v-for="w in records" :key="w.id" :data-testid="'weigh-row-' + w.weigh_code">
            <td>{{ w.weigh_code }}</td>
            <td>{{ w.skin_code }}</td>
            <td>{{ w.shift }}</td>
            <td>{{ w.weight_kg }}</td>
            <td>{{ w.verdict }}</td>
            <td><span class="tag" :class="w.pass_flag ? 'ok' : 'bad'">{{ w.pass_flag ? '已过秤' : '未过' }}</span></td>
            <td style="color:#d98b7a">{{ w.fail_reason || '—' }}</td>
            <td>{{ w.weigher }} / {{ w.inspector }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="panel">
      <h3>蓝皮台账（秤重页先核皮）</h3>
      <table class="data" data-testid="blue-skins-table">
        <thead><tr><th>蓝皮号</th><th>班次</th><th>头数</th><th>台账状态</th><th>最新联检单</th><th>联检</th><th>已开鼓号</th></tr></thead>
        <tbody>
          <tr v-for="s in skins" :key="s.id" :data-testid="'skin-row-' + s.skin_code">
            <td>{{ s.skin_code }}</td>
            <td>{{ s.shift }}</td>
            <td>{{ s.head_count }}</td>
            <td>{{ s.status }}</td>
            <td>{{ s.latest_weigh_code || '—' }}</td>
            <td>
              <span v-if="s.weigh_id" class="tag" :class="s.latest_pass_flag ? 'ok' : 'bad'">
                {{ s.latest_verdict }}
              </span>
              <span v-else class="tag wait">缺秤重</span>
            </td>
            <td>{{ s.drum_code || '—' }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="panel" v-if="canWrite">
      <h3>登记蓝皮秤重联检</h3>
      <div class="row">
        <label>联检单号<input v-model="form.weigh_code" placeholder="WGH-REN-09xx"/></label>
        <label>蓝皮号<input v-model="form.skin_code" list="blue-skin-codes" placeholder="BLUE-REN-09xx"/>
          <datalist id="blue-skin-codes">
            <option v-for="s in skins" :key="s.id" :value="s.skin_code"></option>
          </datalist>
        </label>
        <label>班次
          <select v-model="form.shift">
            <option value="壬班">壬班</option>
            <option value="甲班">甲班</option>
            <option value="乙班">乙班</option>
          </select>
        </label>
        <label>秤重kg<input type="number" step="0.1" v-model.number="form.weight_kg"/></label>
        <label>联检结论
          <select v-model="form.inspect_pass">
            <option :value="true">合格（通过）</option>
            <option :value="false">不合格（未过）</option>
          </select>
        </label>
        <label>秤重员<input v-model="form.weigher" placeholder="周秤"/></label>
        <label>联检员<input v-model="form.inspector" placeholder="吴检"/></label>
        <button class="btn" data-testid="weigh-submit" @click="record">保存联检</button>
      </div>
      <div class="row">
        <label style="min-width:320px;flex:1">备注<input v-model="form.note"/></label>
      </div>
    </div>
  </div>
  `,
};
