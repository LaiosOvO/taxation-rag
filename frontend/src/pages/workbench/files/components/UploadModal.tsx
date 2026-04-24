import { useState, useEffect } from "react";
import { uploadFile } from "../../../../services/files";
import { dataPermissions } from "../../../../services/admin";
import type { DataPermissionRule } from "../../../../services/admin";

interface UploadModalProps {
  onClose: () => void;
  onUploaded: () => void;
}

export default function UploadModal({ onClose, onUploaded }: UploadModalProps) {
  const [file, setFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState(false);

  const [dataPermissionRules, setDataPermissionRules] = useState<DataPermissionRule[]>([]);
  const [dataPermissionRuleId, setDataPermissionRuleId] = useState<number | undefined>();

  const [loading, setLoading] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const [category, setCategory] = useState("");
  const [customCategory, setCustomCategory] = useState("");

  const PRESET_CATEGORIES = ["政策法规", "通知公告", "解读文件", "操作手册", "税种指引", "案例分析", "其他"];

  useEffect(() => {
    dataPermissions.listRules().then(setDataPermissionRules).catch(() => {});
  }, []);

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    setFile(e.dataTransfer.files[0] ?? null);
    setErrors((prev) => ({ ...prev, file: "" }));
  };

  const validate = () => {
    const errs: Record<string, string> = {};
    if (!file) errs.file = "请上传文件";
    return errs;
  };

  const handleClose = () => {
    if (loading && !window.confirm("文件正在上传中，确定要关闭窗口吗？")) return;
    onClose();
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const errs = validate();
    if (Object.keys(errs).length > 0) { setErrors(errs); return; }
    setLoading(true);
    try {
      const finalCategory = category === "custom" ? customCategory : category;
      await uploadFile(file!, "public", dataPermissionRuleId, {
        category: finalCategory || undefined,
      });
      onUploaded();
      onClose();
    } catch (err) {
      setErrors({ file: err instanceof Error ? err.message : "上传失败" });
    } finally {
      setLoading(false);
    }
  };

  const selectCls = "w-full border rounded-lg px-3 h-10 text-sm outline-none transition-colors cursor-pointer appearance-none bg-white";
  const labelCls = "block text-sm font-medium text-[#1A2B3C] mb-1.5";

  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl w-full max-w-lg shadow-xl overflow-hidden">
        <div className="px-6 py-4 border-b border-gray-100 flex items-center justify-between">
          <h3 className="text-base font-semibold text-[#1A2B3C]">上传文件</h3>
          <button onClick={handleClose} className="w-8 h-8 flex items-center justify-center hover:bg-gray-100 rounded-lg cursor-pointer">
            <i className="ri-close-line text-[#718096]" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4 max-h-[80vh] overflow-y-auto">
          {/* 文件选择 */}
          <div>
            <label className={labelCls}>选择文件</label>
            <div
              onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
              onDragLeave={() => setDragOver(false)}
              onDrop={handleDrop}
              className={`border-2 border-dashed rounded-xl p-6 text-center transition-colors cursor-pointer ${
                dragOver ? "border-[#0EA5A0] bg-[#0EA5A0]/5" : errors.file ? "border-red-300 bg-red-50/30" : "border-gray-200 hover:border-[#0EA5A0]/50"
              }`}
              onClick={() => document.getElementById("file-input")?.click()}
            >
              {file ? (
                <div className="flex items-center gap-3 justify-center max-w-full">
                  <i className="ri-file-line text-[#0EA5A0] text-lg shrink-0" />
                  <span className="text-sm text-[#1A2B3C] truncate max-w-[320px]" title={file.name}>{file.name}</span>
                  <button type="button" onClick={(ev) => { ev.stopPropagation(); setFile(null); }} className="text-[#718096] hover:text-red-500 cursor-pointer shrink-0">
                    <i className="ri-close-line text-sm" />
                  </button>
                </div>
              ) : (
                <>
                  <i className="ri-upload-cloud-2-line text-3xl text-[#718096] mb-2 block" />
                  <p className="text-sm text-[#718096]">点击或拖拽文件到此处上传</p>
                  <p className="text-xs text-[#718096]/60 mt-1">支持 PDF、Word、Excel、PPT 等格式</p>
                </>
              )}
              <input type="file" id="file-input" className="hidden" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setErrors((prev) => ({ ...prev, file: "" })); }} />
            </div>
            {errors.file && <p className="text-red-500 text-xs mt-1">{errors.file}</p>}
          </div>

          <div>
            <label className={labelCls}>文件分类</label>
            <select className={`${selectCls} border-gray-200 focus:border-[#0EA5A0]`} value={category} onChange={(e) => { setCategory(e.target.value); if (e.target.value !== "custom") setCustomCategory(""); }}>
              <option value="">请选择分类</option>
              {PRESET_CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}
              <option value="custom">自定义分类...</option>
            </select>
          </div>

          {/* 自定义分类输入 */}
          {category === "custom" && (
            <div>
              <label className={labelCls}>自定义分类名称</label>
              <input type="text" className={`${selectCls} border-gray-200 focus:border-[#0EA5A0]`} value={customCategory} onChange={(e) => setCustomCategory(e.target.value)} placeholder="输入分类名称" />
            </div>
          )}

          <div>
            <label className={labelCls}>数据权限</label>
            <select className={`${selectCls} border-gray-200 focus:border-[#0EA5A0]`} value={dataPermissionRuleId ?? ""} onChange={(e) => setDataPermissionRuleId(e.target.value ? Number(e.target.value) : undefined)}>
              <option value="">不绑定规则</option>
              {dataPermissionRules.map((rule) => (
                <option key={rule.id} value={rule.id}>{rule.name}</option>
              ))}
            </select>
          </div>

          <p className="text-xs text-[#718096]">文件访问范围以所选数据权限规则为准；如不绑定规则，则默认全公司可见。</p>

          {/* 按钮 */}
          <div className="flex gap-3 pt-2">
            <button type="button" onClick={handleClose} className="flex-1 h-10 border border-gray-200 text-[#4A5568] rounded-lg text-sm hover:bg-gray-50 cursor-pointer whitespace-nowrap">取消</button>
            <button type="submit" disabled={loading} className="flex-1 h-10 bg-[#0EA5A0] hover:bg-[#0D9590] text-white rounded-lg text-sm font-medium disabled:opacity-60 flex items-center justify-center gap-2 cursor-pointer whitespace-nowrap">
              {loading ? <><i className="ri-loader-4-line animate-spin" />上传中...</> : "确认上传"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
