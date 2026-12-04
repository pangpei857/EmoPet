# Surround Sound 叹气检测

模型作者为 Ayush Kumar Bar 和 Promila Ghosh。上游模型卡标注 CC BY-NC-SA 4.0。转换后的模型保留相同许可。其训练数据还有单独的使用条件，见上游说明。[模型卡](https://huggingface.co/theboringai-work/surround-sound) · [许可](https://creativecommons.org/licenses/by-nc-sa/4.0/) · [项目及训练数据说明](https://github.com/theboringai-work/surround-sound#data-and-licensing)

桌宠将已获授权的权重转换为 CPU ONNX，保留原模型的频谱处理、网络和 sigh 输出，并把两档官方阈值写进模型。桌宠每半秒分析最近两秒的麦克风声音，短片段按上游做法补零。实时窗口及提醒策略与上游整段文件评测不同。

转换使用上游代码版本 `e6a02a984833a02ee82ff771111be5c8c9917b36`，对应的 Hugging Face 权重版本为 `82105fd4e7c7b3e96dc0fa8648df26e80f6f879c`。在独立的开发环境安装 CPU 版 torch 2.6.0、torchaudio 2.6.0、numpy、safetensors、onnx 1.17 和 onnxruntime，然后运行下列命令。转换器对照原模型验证输出，一致后才写入程序资源目录。

```powershell
python tools/export_surround_sound.py <上游源码目录> <已授权的权重目录>
```

成功后，重新开启叹气检测，状态栏会显示 Surround Sound。打包脚本会选择该 ONNX；没有它时使用现有 YAMNet。
