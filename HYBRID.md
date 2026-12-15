# 本地混合检索与工具调用

业务后端使用 Python 3.11，建议单进程启动。进入项目根目录执行以下命令。

~~~bash
conda activate ai_shang
python -m pip install -r requirements.txt
# 仅使用 Hugging Face 格式的编码器或重排模型时追加
python -m pip install "sentence-transformers>=3.4,<5" "transformers>=4.51,<5" "torch>=2.6"
~~~

## 索引与模型

将 .env.example 新增的检索配置复制到已有 .env。保留自己的 MySQL 和模型配置。ES_URL 默认 http://127.0.0.1:9200，支持本机 HTTPS 和 ES_CA、ES_USER、ES_PASSWORD。使用专属 ES_INDEX 和 CHROMA_COLLECTION。示例仅供本机开发：

~~~bash
docker run -d --name hx-search -p 127.0.0.1:9200:9200 -e discovery.type=single-node -e xpack.security.enabled=false -e ES_JAVA_OPTS="-Xms512m -Xmx512m" -v hx-search-data:/usr/share/elasticsearch/data docker.elastic.co/elasticsearch/elasticsearch:8.12.0
~~~

* DENSE_MODEL_PATH 指向本地句向量模型，例如 bge-small-zh-v1.5。留空仅使用开发用的哈希向量。更换模型时换用新集合并重建。
* RERANKER_PATH 指向本地单分数 CrossEncoder，例如 bge-reranker-base。没有权重时有候选的检索会报错，避免误把 RRF 当成重排。
* 模型目录顶层同时包含 model.onnx、tokenizer.json 时使用 ONNX Runtime CPU。支持 BERT 风格输入和最多 512 token，向量输出为句向量或 CLS，重排输出每对文本一个分数。其他目录用 Sentence Transformers 本地加载，RAG_DEVICE 可设 cpu 或 cuda。
* 运行应用后在知识库执行一次重建。仅加载本机文件，不自动下载权重。写入时先解析再更新两个索引，按来源清理旧分块。MySQL、文件和两套索引之间没有分布式事务，部分写入失败后请修复并全量重建。

## 数据流

上传上限 32 MB。按后缀选解析器，实际打开并验证内容。TXT、MD、CSV 支持 UTF-8 和 GB18030，DOCX 提取段落和表格，XLSX 读取工作表的缓存值。PDF 按页处理，空文本、乱码占比过高或大图少字时使用 RapidOCR。PNG、JPEG 直接 OCR。空文档和不支持的格式报错。Office 嵌入图片不做 OCR。LlamaIndex BaseReader 输出 Document，携带页号或表序号与 OCR 标志，切块后同步写入 Chroma 和 ES。

ES 使用内置 standard 分析器和 BM25。每路默认召回 30 条，按来源和块序号融合，RRF = Σ 权重 / (60 + 从 1 开始的排名)。编号或引号精确查询向量权重 25%，其他短查询 40%，长句和解释类查询 70%，其余 55%。另一侧取补数；一路无命中时给有结果的一路 100%。这是查询特征启发式权重，未经标注集训练。前 20 条送入重排，默认返回 4 条；重排分数不是置信概率。

LangGraph 负责规划、执行与终止，LangChain StructuredTool 根据本地注册函数的签名校验参数。沿用意图白名单、最多五轮、调用链和本地 Qwen 服务。未开启模型的旧版规则查询不走图。

## 测试

~~~bash
cd backend
python -m unittest -v test_hybrid test_intent
# 已启动独立 ES 服务后，PowerShell 用 $env:TEST_LOCAL_ES='1'
TEST_LOCAL_ES=1 python -m unittest -v test_hybrid
~~~

ES 集成测试只写随机测试索引并在结束时清理，Chroma 使用临时内存集合。测试用固定重排分数和模拟 Qwen 输出，不衡量生产模型质量。
