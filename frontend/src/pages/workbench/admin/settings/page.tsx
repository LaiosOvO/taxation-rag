import { useCallback, useEffect, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { settings as settingsApi } from "../../../../services/admin";
import { ensurePermission } from "../../../../utils/permissions";

type RuntimeSetting = {
  key: string;
  label: string;
  desc: string;
  emptyText?: string;
};

const RUNTIME_SETTINGS: RuntimeSetting[] = [
  {
    key: "chat_model",
    label: "对话模型",
    desc: "智能问答主模型，当前后端实际会读取这个运行配置。",
  },
  {
    key: "pageindex_model",
    label: "PageIndex 模型",
    desc: "文件选择、树搜索等检索推理链路使用的模型。",
  },
  {
    key: "embedding_model",
    label: "Embedding 模型",
    desc: "向量化与检索相关链路使用的模型。",
  },
  {
    key: "dashscope_vl_model",
    label: "视觉模型",
    desc: "图片/视觉理解链路使用的模型。",
  },
  {
    key: "vllm_api_base",
    label: "vLLM API 地址",
    desc: "当前服务请求的大模型网关地址。",
  },
];

export default function SystemSettingsPage() {
  const { user } = useOutletContext<{ user: import("../../../../services/auth").UserInfo | null }>();
  const [toast, setToast] = useState("");
  const [pageLoading, setPageLoading] = useState(true);
  const [runtimeValues, setRuntimeValues] = useState<Record<string, string>>({});

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(""), 2000);
  }, []);

  const loadSettings = useCallback(async () => {
    if (!ensurePermission(user, "settings:read", showToast)) {
      setPageLoading(false);
      return;
    }
    try {
      setPageLoading(true);
      const data = await settingsApi.get();
      const next: Record<string, string> = {};
      for (const item of RUNTIME_SETTINGS) {
        next[item.key] = data[item.key] || "";
      }
      setRuntimeValues(next);
    } catch (err) {
      console.error("Failed to load settings:", err);
      showToast("加载设置失败");
    } finally {
      setPageLoading(false);
    }
  }, [showToast, user]);

  useEffect(() => {
    loadSettings();
  }, [loadSettings]);

  if (pageLoading) {
    return (
      <div className="flex items-center justify-center py-20 text-[#718096]">
        <i className="ri-loader-4-line animate-spin text-lg mr-2" />
        加载设置...
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {toast && (
        <div className="fixed top-4 right-4 z-50 bg-[#0EA5A0] text-white text-sm px-4 py-2.5 rounded-lg shadow-md">
          <i className="ri-checkbox-circle-line mr-2" />
          {toast}
        </div>
      )}

      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-lg font-bold text-[#1A2B3C]">系统设置</h1>
          <p className="text-sm text-[#718096] mt-0.5">
            当前仅保留已经实际接入运行链路的配置项，未生效的展示项已移除。
          </p>
        </div>
        <button
          onClick={() => loadSettings()}
          className="flex items-center gap-2 px-4 h-9 bg-white border border-gray-200 hover:border-[#0EA5A0] text-[#4A5568] hover:text-[#0EA5A0] text-sm font-medium rounded-lg cursor-pointer whitespace-nowrap"
        >
          <i className="ri-refresh-line" />
          刷新
        </button>
      </div>


      <div className="bg-white rounded-xl border border-gray-100 overflow-hidden">
        <div className="px-5 py-4 border-b border-gray-100">
          <h3 className="text-sm font-semibold text-[#1A2B3C]">实际生效的运行配置</h3>
          <p className="text-xs text-[#718096] mt-1">
            以下字段来自当前后端可读取的运行配置。
          </p>
        </div>
        <div className="divide-y divide-gray-100">
          {RUNTIME_SETTINGS.map((item) => {
            const value = (runtimeValues[item.key] || "").trim();
            return (
              <div key={item.key} className="px-5 py-4 flex items-start justify-between gap-6">
                <div className="min-w-0">
                  <p className="text-sm font-medium text-[#1A2B3C]">{item.label}</p>
                  <p className="text-xs text-[#718096] mt-1 leading-5">{item.desc}</p>
                </div>
                <div className="max-w-[52%] min-w-[280px] rounded-lg bg-[#F4F8FB] border border-gray-100 px-3 py-2 text-sm text-[#1A2B3C] break-all">
                  {value || item.emptyText || "未配置"}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
