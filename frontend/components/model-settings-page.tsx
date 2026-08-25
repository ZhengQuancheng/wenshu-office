"use client";

import {
  AlertTriangle,
  ArrowLeft,
  BrainCircuit,
  Check,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  LoaderCircle,
  RotateCcw,
  Save,
  Server,
  Sparkles,
  TestTube2,
  X,
} from "lucide-react";
import Link from "next/link";
import { FormEvent, ReactNode, useCallback, useEffect, useMemo, useState } from "react";

import { systemApi } from "@/lib/api";
import type { ConnectionTestResult, RuntimeSettings, RuntimeSettingsUpdate } from "@/lib/types";

type Notice = { kind: "success" | "error"; message: string } | null;

const EMPTY_FORM: RuntimeSettingsUpdate = {
  main_model_base_url: "https://api.deepseek.com",
  main_model_id: "deepseek-v4-flash",
  main_model_api_key: null,
};

function toForm(settings: RuntimeSettings): RuntimeSettingsUpdate {
  return {
    main_model_base_url: settings.main_model_base_url,
    main_model_id: settings.main_model_id,
    main_model_api_key: null,
  };
}

function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label className="settings-field">
      <span className="settings-field__label">{label}</span>
      {children}
      {hint && <span className="settings-field__hint">{hint}</span>}
    </label>
  );
}

function SecretInput({
  value,
  onChange,
  configured,
  id,
}: {
  value: string;
  onChange: (value: string) => void;
  configured: boolean;
  id: string;
}) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="secret-input">
      <KeyRound size={15} aria-hidden="true" />
      <input
        id={id}
        type={visible ? "text" : "password"}
        autoComplete="new-password"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={configured ? "已安全配置 · 留空保持不变" : "输入 API Key"}
      />
      <button
        type="button"
        onClick={() => setVisible((current) => !current)}
        aria-label={visible ? "隐藏 API Key" : "显示 API Key"}
      >
        {visible ? <EyeOff size={15} /> : <Eye size={15} />}
      </button>
    </div>
  );
}

export function ModelSettingsPage() {
  const [saved, setSaved] = useState<RuntimeSettings | null>(null);
  const [form, setForm] = useState<RuntimeSettingsUpdate>(EMPTY_FORM);
  const [mainModelKey, setMainModelKey] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<ConnectionTestResult | null>(null);
  const [notice, setNotice] = useState<Notice>(null);

  const load = useCallback(async () => {
    try {
      const settings = await systemApi.settings();
      setSaved(settings);
      setForm(toForm(settings));
    } catch (error) {
      setNotice({ kind: "error", message: error instanceof Error ? error.message : "配置加载失败" });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const frame = window.requestAnimationFrame(() => void load());
    return () => window.cancelAnimationFrame(frame);
  }, [load]);

  const dirty = useMemo(() => {
    if (!saved) return false;
    return (
      JSON.stringify(form) !== JSON.stringify(toForm(saved)) || Boolean(mainModelKey.trim())
    );
  }, [form, mainModelKey, saved]);

  function patch<K extends keyof RuntimeSettingsUpdate>(key: K, value: RuntimeSettingsUpdate[K]) {
    setForm((current) => ({ ...current, [key]: value }));
    setTestResult(null);
  }

  function reset() {
    if (!saved) return;
    setForm(toForm(saved));
    setMainModelKey("");
    setNotice(null);
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setNotice(null);
    try {
      const next = await systemApi.saveSettings({
        ...form,
        main_model_api_key: mainModelKey.trim() || null,
      });
      setSaved(next);
      setForm(toForm(next));
      setMainModelKey("");
      setTestResult(null);
      setNotice({ kind: "success", message: "配置已保存并应用到后续请求" });
    } catch (error) {
      setNotice({ kind: "error", message: error instanceof Error ? error.message : "配置保存失败" });
    } finally {
      setSaving(false);
    }
  }

  async function testConnection() {
    setTesting(true);
    setNotice(null);
    try {
      const result = await systemApi.testComponent("main_model");
      setTestResult(result);
    } catch (error) {
      setNotice({ kind: "error", message: error instanceof Error ? error.message : "连接测试失败" });
    } finally {
      setTesting(false);
    }
  }

  if (loading) {
    return (
      <main className="settings-loading">
        <div className="brand__mark" aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
        <LoaderCircle className="spin" size={19} />
        <span>正在读取运行配置…</span>
      </main>
    );
  }

  return (
    <main className="settings-page">
      <header className="settings-topbar">
        <Link href="/" className="settings-back">
          <ArrowLeft size={16} />返回工作台
        </Link>
        <div className="settings-brand">
          <div className="brand__mark" aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
          <span>文枢</span>
        </div>
        <span className={`save-state ${dirty ? "save-state--dirty" : ""}`}>
          <span />
          {dirty ? "有未保存更改" : "配置已同步"}
        </span>
      </header>

      <form className="settings-content" onSubmit={save}>
        <section className="settings-hero">
          <div>
            <p className="eyebrow">MODEL CONTROL</p>
            <h1>模型配置</h1>
            <p>
              文枢只连接一个主模型：任何 OpenAI Chat Completions 兼容的服务都可以，无需
              Embedding 与 Reranker。保存后立即应用到新的对话。
            </p>
          </div>
          <div className="settings-hero__summary">
            <div>
              <span>当前模型</span>
              <strong>{saved?.main_model_id ?? "—"}</strong>
            </div>
            <div>
              <span>API Key</span>
              <strong>{saved?.credentials.main_model ? "已配置" : "未设置"}</strong>
            </div>
          </div>
        </section>

        {notice && (
          <div className={`settings-notice settings-notice--${notice.kind}`} role="status">
            {notice.kind === "success" ? <Check size={16} /> : <AlertTriangle size={16} />}
            <span>{notice.message}</span>
            <button type="button" onClick={() => setNotice(null)} aria-label="关闭提示">
              <X size={14} />
            </button>
          </div>
        )}

        <section className="settings-card settings-card--accent-main">
          <div className="settings-card__header">
            <div className="settings-card__title">
              <span className="settings-card__icon">
                <BrainCircuit size={20} />
              </span>
              <div>
                <p>GENERATION</p>
                <h2>主模型</h2>
                <span>负责理解需求、调用办公 Skill 与生成文件，是文枢唯一的模型依赖</span>
              </div>
            </div>
            <div className="provider-state">
              <span className={saved?.credentials.main_model ? "provider-state--ready" : "provider-state--missing"} />
              {saved?.credentials.main_model ? "API Key 已配置" : "API Key 未设置"}
            </div>
          </div>
          <div className="settings-grid settings-grid--three">
            <Field label="模型名称 / ID" hint="填写服务端实际暴露的模型标识">
              <div className="input-shell">
                <Sparkles size={15} />
                <input
                  value={form.main_model_id}
                  onChange={(event) => patch("main_model_id", event.target.value)}
                  required
                />
              </div>
            </Field>
            <Field label="服务地址" hint="OpenAI Chat Completions 兼容 API 的基础 URL">
              <div className="input-shell">
                <Server size={15} />
                <input
                  type="url"
                  value={form.main_model_base_url}
                  onChange={(event) => patch("main_model_base_url", event.target.value)}
                  required
                />
              </div>
            </Field>
            <Field label="API Key" hint="留空保持当前值；无需鉴权的本地服务可不填">
              <SecretInput
                id="main-model-key"
                value={mainModelKey}
                onChange={setMainModelKey}
                configured={Boolean(saved?.credentials.main_model)}
              />
            </Field>
          </div>
          <div className="connection-test">
            {testResult && (
              <span className="connection-test__result">
                <CheckCircle2 size={13} /> {testResult.message} · {testResult.latency_ms} ms
              </span>
            )}
            <button
              className="test-button"
              type="button"
              disabled={dirty || testing}
              title={dirty ? "请先保存更改" : "使用当前已保存配置发送一次最小请求"}
              onClick={() => void testConnection()}
            >
              {testing ? <LoaderCircle className="spin" size={14} /> : <TestTube2 size={14} />}
              {dirty ? "保存后测试" : testing ? "测试中" : "测试连接"}
            </button>
          </div>
        </section>

        <footer className="settings-actions">
          <div>
            <AlertTriangle size={15} />
            <span>
              配置保存在本机 <code>data/runtime-config.json</code>，API Key 不会发送到前端。
            </span>
          </div>
          <button className="reset-button" type="button" disabled={!dirty || saving} onClick={reset}>
            <RotateCcw size={15} />撤销更改
          </button>
          <button className="save-button" type="submit" disabled={!dirty || saving}>
            {saving ? <LoaderCircle className="spin" size={16} /> : <Save size={16} />}
            {saving ? "正在应用…" : "保存并应用"}
          </button>
        </footer>
      </form>
    </main>
  );
}
