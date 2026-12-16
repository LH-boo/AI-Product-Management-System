# 电商双模型微调

独立复现代码，参数为可调起点。样例均为合成数据，仅用于检查格式，不包含历史权重、训练集或训练结果。

在本目录内使用 Python 3.11 虚拟环境。先运行纯 Python 校验。

~~~sh
python train.py bert intent.example.jsonl --check
python train.py qwen sft.example.jsonl --check
pip install -r requirements.txt
python train.py bert train-intent.jsonl --valid valid-intent.jsonl --out outputs/bert
python train.py qwen train-sft.jsonl --valid valid-sft.jsonl --out outputs/qwen-lora
~~~

自行准备与示例同格式的脱敏数据，按商品、对话或问题簇拆分训练和验证集，两个集合不能含相同问句。--model 可传本地模型目录。首次使用默认模型需要下载权重。Qwen 建议在支持 BF16 且显存充足的 GPU 上运行。显存不足时先缩短样本与 --length。仅检查格式不会加载模型。

## 分类器

bert-base-chinese 全参数单标签微调，保存分类头和 id2label。验证记录准确率及损失。业务端将 INTENT_MODEL_PATH 指向 outputs/bert 的绝对路径，INTENT_MAX_LENGTH 与训练保持一致（默认 128）。清空旧 INTENT_LABEL_MAP、INTENT_ADAPTER。标签与 backend/services/intent.py 对齐，低置信度走澄清。另用业务留出集检查库存和售后混淆、分标签召回与阈值。

## 生成模型

Qwen3-8B 使用非思考模板，提示词和填充位置屏蔽损失，仅监督答案与结束符。默认训练注意力投影 LoRA，保存适配器而非完整模型。验证关注损失及留出问题的事实一致性、缺条件追问和工具参数正确性。样例不包含工具调用训练。部署时参照 ../AUTODL.md 加载相同基座和适配器，服务别名 qwen8b。接入前单独测试工具调用和模板兼容性。
