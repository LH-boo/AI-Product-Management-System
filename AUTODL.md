# 在 AutoDL 上运行两个本地模型

两个聊天入口共用意图识别。第一个模型选择任务，第二个模型 Qwen 8B 负责工具调用和回答。没有配置任何意图模型时保留旧入口逻辑。双模型模式仅连接同机回环地址，不读取云端 Key，RAG 配置见 [混合检索部署](HYBRID.md)。首次使用请在知识库页面重建索引。

## 1. 启动 Qwen

以下以 Qwen3-8B、完整或合并后的 Hugging Face 权重、支持 Hermes 工具解析的 vLLM 为例。模型目录需含 tokenizer 和聊天模板。推荐单独使用与 AutoDL 显卡驱动匹配的 vLLM 环境，避免和业务依赖冲突。在第一个终端执行：

~~~bash
export HF_HUB_OFFLINE=1
vllm serve /root/autodl-tmp/qwen8b --served-model-name qwen8b   --host 127.0.0.1 --port 8001 --max-model-len 8192   --enable-auto-tool-choice --tool-call-parser hermes   --default-chat-template-kwargs '{"enable_thinking":false}'
~~~

若只有 Qwen LoRA，请使用原始基座目录替换上面的模型路径，把服务名改成 base，追加参数
`--enable-lora --lora-modules qwen8b=/root/autodl-tmp/qwen-lora`。业务端仍请求 qwen8b。按适配器实际 rank 设置 vLLM 的 `--max-lora-rank`。模板及工具格式须符合微调数据。显存不足时调整上下文或量化方案。

## 2. 业务环境和意图权重

另开终端，在项目根目录，按 README 初始化 MySQL，安装业务依赖。建议 Python 3.11。

~~~bash
pip install -r requirements.txt
cp -n .env.example .env
~~~

编辑根目录 .env 的 MYSQL_PASSWORD，选择下面一种意图模型。

**A. 单标签分类模型**。默认使用 CPU，避免与 Qwen 抢显存。安装与模型架构兼容的 PyTorch 和 Transformers，例如：

~~~bash
pip install "torch>=2.6" "transformers>=4.51,<5" "peft>=0.15,<0.18"
~~~

INTENT_MODEL_PATH 指向包含分类头、config.json 和 tokenizer 的完整 Hugging Face 分类目录。若另有分类 LoRA，该路径填匹配类别数的分类基座，INTENT_ADAPTER 填本地适配器目录，确保分类头已保存。使用原训练的最大长度和标签顺序。多标签、单 logit 二分类或自定义网络需要另写推理适配。

**B. 生成式意图模型**。删除 .env 中的 INTENT_MODEL_PATH 行，取消 INTENT_BASE_URL 和 INTENT_MODEL 的注释。另启本地 OpenAI 兼容服务，例如在 vLLM 环境运行：

~~~bash
HF_HUB_OFFLINE=1 vllm serve /root/autodl-tmp/intent --served-model-name intent   --host 127.0.0.1 --port 8002 --gpu-memory-utilization 0.2 --max-model-len 2048
~~~

同卡部署时同步降低 Qwen 的显存占比，例如加 `--gpu-memory-utilization 0.7`，实际需能容纳两个模型和 KV 缓存。可用 INTENT_PROMPT 覆盖系统提示以匹配训练格式，输出为纯标签或 {"intent":"inventory"}。生成式模式不估算置信度。

## 3. 对齐标签

| 目标标签 | 行为 |
|---|---|
| product | 商品搜索、分类与详情 |
| inventory | 库存查询与预警 |
| order | 订单搜索与统计 |
| analytics | 销售统计与排行 |
| agent | 跨领域，可访问全部九个只读工具 |
| knowledge | 检索文档，有资料时由 Qwen 回答 |
| chat | Qwen 直接回答 |
| unknown | 请用户澄清，不查库 |

优先按类别编号映射，其次按模型 id2label 或生成的标签映射。已经使用表中标签则无需配置。示例仅展示格式，务必按实际训练集修改：

~~~ini
INTENT_LABEL_MAP='{"0":"inventory","1":"product","售后咨询":"knowledge","普通问答":"chat"}'
~~~

未知标签、分类 softmax 最高分低于 INTENT_THRESHOLD 时进入澄清。权重加载或服务出错时请检查日志和接口报错。不会自动切换云服务。

## 4. 验证

~~~bash
cd backend
python -m unittest test_intent
HF_HUB_OFFLINE=1 uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1
~~~

另开终端，分别验证意图、自动问答和 Agent。第一个请求只调用意图模型。预期库存问题返回 inventory，回答中的 tool_calls 应包含库存工具。

~~~bash
for path in intent chat agent/chat; do
  curl -sS "http://127.0.0.1:8000/api/ai/$path" -H 'Content-Type: application/json'     -d '{"question":"哪些商品库存不足？"}'
  echo
done
~~~

通过 SSH 端口转发访问 8000。模型端口无需对外开放。更换权重或修改配置后重启对应进程。
