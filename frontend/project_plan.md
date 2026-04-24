# 融和医疗全域AI系统 — 项目规划

## 1. 项目描述

**产品定位**：部署于企业内网的智能知识管理平台，面向医疗制药企业  
**目标用户**：研发、临床、注册、质量等部门员工；系统管理员、部门主管、普通员工三类角色  
**核心价值**：统一知识库管理 + AI智能问答 + 智能文档生成 + 多维权限管控  
**访问方式**：PC端（主）+ 移动端H5（辅）响应式

## 2. 页面结构

```
/                          门户首页（无需登录）
/login                     登录页
/register                  注册页
/forgot-password           找回密码页

/workbench                 主工作台（登录后，重定向至 /workbench/ai-chat）
/workbench/ai-chat         AI智能问答（默认着陆页）
/workbench/doc-gen         智能文档生成
/workbench/files           文件管理
/workbench/files/:id       文件详情
/workbench/projects        项目中心
/workbench/admin/users     用户管理（管理员）
/workbench/admin/roles     角色管理（管理员）
/workbench/admin/departments 部门管理（管理员）
/workbench/admin/jobs      工种管理（管理员）
/workbench/admin/menus     菜单管理（管理员）
```

## 3. 核心功能清单

- [x] 门户首页（品牌展示 + 登录入口）
- [x] 登录 / 注册 / 找回密码
- [x] 主工作台布局（左侧导航 + 顶部栏）
- [x] AI智能问答（对话气泡 + Markdown渲染 + 历史侧边栏）
- [x] 智能文档生成（模板上传 + 参考文件选择 + 预览）
- [x] 文件管理（表格 + 上传弹窗 + 文件详情页）
- [x] 项目中心（表格 + 新建弹窗）
- [x] 用户管理（待审批高亮 + 编辑弹窗）
- [x] 角色管理（权限配置弹窗）
- [x] 部门管理 / 工种管理（标准CRUD表格）
- [x] 菜单管理（树形表格）

## 4. 数据模型（前端Mock）

当前阶段使用 Mock 数据，后续可对接 Supabase。

### 用户数据
| 字段 | 类型 | 说明 |
|------|------|------|
| id | string | 唯一标识 |
| username | string | 用户名 |
| realName | string | 真实姓名 |
| department | string | 部门 |
| jobType | string | 工种 |
| role | string | 角色 |
| status | enum | 启用/禁用/待审批 |

### 文件数据
| 字段 | 类型 | 说明 |
|------|------|------|
| id | string | 唯一标识 |
| name | string | 文件名 |
| type | string | 文件类型 |
| size | number | 文件大小 |
| project | string | 所属项目 |
| permission | string | 权限级别 |
| stage | string | 工种阶段 |
| uploader | string | 上传者 |
| uploadTime | string | 上传时间 |
| indexStatus | enum | 待处理/索引中/已完成 |

### 项目数据
| 字段 | 类型 | 说明 |
|------|------|------|
| id | string | 唯一标识 |
| name | string | 项目名称 |
| code | string | 项目编号 |
| leader | string | 负责人 |
| department | string | 所属部门 |
| progress | number | 进度百分比 |
| status | enum | 进行中/已完成/暂停 |

## 5. 后端 / 第三方集成计划

- **Supabase**：后续可接入，用于用户认证、数据持久化、文件存储
- **当前阶段**：全部使用前端Mock数据，无需后端支持

## 6. 开发阶段计划

### Phase 1：门户首页 + 认证页 + 主工作台框架 ✅
- 目标：完成可视化展示的核心页面骨架
- 交付物：首页、登录/注册、工作台布局和所有功能子页面

### Phase 2：数据接入（可选）
- 目标：对接 Supabase 实现真实登录与数据存储
- 交付物：真实的用户认证流程、文件上传存储
