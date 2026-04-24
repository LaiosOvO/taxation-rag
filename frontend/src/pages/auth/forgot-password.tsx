import { useState } from "react";
import { Link } from "react-router-dom";
import api from "../../services/api";

export default function ForgotPasswordPage() {
  const [username, setUsername] = useState("");
  const [note, setNote] = useState("");
  const [loading, setLoading] = useState(false);
  const [success, setSuccess] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!username.trim()) {
      setError("请输入用户名");
      return;
    }
    setLoading(true);
    setError("");
    try {
      await api.post("/auth/forgot-password", {
        username: username.trim(),
        note: note.trim() || undefined,
      });
      setSuccess(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "提交失败");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-[100dvh] flex items-center justify-center bg-[#F4F8FB] overflow-y-auto p-4">
      <div className="bg-white rounded-2xl p-10 max-w-md w-full shadow-sm border border-gray-100 my-4">
        {/* Logo */}
        <div className="flex items-center gap-2 mb-8">
          <img src="https://public.readdy.ai/ai/img_res/a84828b1-10f3-4f8c-851b-b2f4fe56a73c.png" alt="税务解答RAG" className="h-7 w-auto" />
          <span className="text-[#1A2B3C] font-semibold text-sm">税务解答RAG</span>
        </div>

        <div className="mb-6">
          <h2 className="text-xl font-bold text-[#1A2B3C] mb-1">找回密码</h2>
          <p className="text-[#718096] text-sm">
            提交密码重置申请后，管理员可在后台看到并处理。
          </p>
        </div>

        {success ? (
          <div className="space-y-4">
            <div className="bg-emerald-50 border border-emerald-200 rounded-lg p-3 text-emerald-700 text-xs leading-relaxed">
              <i className="ri-checkbox-circle-line mr-1" />
              申请已提交，管理员登录后台后可以看到并处理。
            </div>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4 overflow-y-auto">
            <div>
              <label className="block text-sm font-medium text-[#1A2B3C] mb-1.5">用户名</label>
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="请输入登录用户名"
                className="w-full border border-gray-200 rounded-lg px-3 h-10 text-base md:text-sm outline-none focus:border-[#0EA5A0]"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-[#1A2B3C] mb-1.5">补充说明</label>
              <textarea
                rows={3}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="例如：忘记密码、账号被锁定等"
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-base md:text-sm outline-none focus:border-[#0EA5A0]"
              />
            </div>
            <div className="rounded-lg border border-gray-200 bg-[#F8FAFC] p-4 text-sm text-[#4A5568] leading-relaxed">
              <p className="font-medium text-[#1A2B3C] mb-2">建议填写：</p>
              <ul className="space-y-1 text-xs">
                <li>1. 登录用户名</li>
                <li>2. 需要重置密码的原因</li>
              </ul>
            </div>
            {error && <p className="text-red-500 text-xs">{error}</p>}
            <button
              type="submit"
              disabled={loading}
              className="w-full h-11 bg-[#0EA5A0] hover:bg-[#0D9590] text-white rounded-lg text-sm font-semibold transition-all disabled:opacity-60 flex items-center justify-center gap-2 cursor-pointer whitespace-nowrap"
            >
              {loading ? <><i className="ri-loader-4-line animate-spin" />提交中...</> : "提交申请"}
            </button>
          </form>
        )}

        <p className="text-center text-sm text-[#718096] mt-5">
          <Link to="/login" className="text-[#0EA5A0] font-medium hover:underline flex items-center justify-center gap-1">
            <i className="ri-arrow-left-line text-xs" />
            返回登录
          </Link>
        </p>
      </div>
    </div>
  );
}
