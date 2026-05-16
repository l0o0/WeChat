#!/usr/bin/env python3
"""
DeepSeek 文献批量总结脚本

统计两个模型 (deepseek-v4-flash 和 deepseek-v4-pro) 处理多篇文献的 token 消耗
"""

import os
import json
import time
import requests
from pathlib import Path
from datetime import datetime

# ==================== 配置 ====================
API_KEY = "sk-d34ccb1d6a734970b52512abb8651e0c"
BASE_URL = "https://api.deepseek.com"
MODELS = ["deepseek-v4-flash", "deepseek-v4-pro"]

# 输入输出目录
INPUT_DIR = "/home/l0o0/workspace/papers/converted_markdown"
OUTPUT_DIR = "/home/l0o0/workspace/papers/summaries"

# 价格 (USD per 1M tokens) - 根据 DeepSeek 官方定价
PRICING = {
    "deepseek-v4-flash": {"input": 0.1, "output": 0.3, "cache_hit": 0.01},
    "deepseek-v4-pro": {"input": 1.0, "output": 3.0, "cache_hit": 0.1},
}

# 系统 Prompt
SYSTEM_PROMPT = """你是一位专业的学术文献分析专家。请对提供的文献进行系统性总结，输出包含以下部分：

1. **文献基本信息**
   - 标题、作者、机构
   - 发表年份、期刊/书籍

2. **研究背景与问题**
   - 研究背景
   - 核心研究问题

3. **研究方法**
   - 采用的研究方法
   - 数据来源

4. **主要发现/观点**
   - 核心论点（3-5 条）
   - 关键发现

5. **创新点与贡献**
   - 理论贡献
   - 实践价值

6. **局限性与未来方向**
   - 研究局限
   - 未来研究方向

请用学术性语言，保持简洁清晰，使用 Markdown 格式。"""

# ==================== 函数 ====================

def get_md_files(directory):
    """获取所有 Markdown 文件"""
    files = []
    for f in sorted(os.listdir(directory)):
        if f.endswith('.md') and not f.startswith('.._'):
            files.append(os.path.join(directory, f))
    return files

def read_document(path, max_chars=15000):
    """读取文档内容"""
    with open(path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    if len(content) > max_chars:
        content = content[:max_chars] + "\n\n...（内容已截断）"
    
    return content

def call_deepseek(model, user_content, max_retries=3):
    """调用 DeepSeek API"""
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"请总结以下文献内容：\n\n{user_content}"}
        ],
        "stream": False
    }
    
    for attempt in range(max_retries):
        try:
            response = requests.post(
                f"{BASE_URL}/v1/chat/completions",
                headers=headers,
                json=payload,
                timeout=180
            )
            
            if response.status_code == 200:
                return response.json()
            else:
                print(f"   ⚠️  HTTP {response.status_code}, 重试 ({attempt+1}/{max_retries})...")
                time.sleep(2 ** attempt)
                
        except Exception as e:
            print(f"   ⚠️  错误：{e}, 重试 ({attempt+1}/{max_retries})...")
            time.sleep(2 ** attempt)
    
    return None

def calculate_cost(usage, model):
    """计算花费"""
    price = PRICING.get(model, {"input": 0, "output": 0, "cache_hit": 0})
    
    input_tokens = usage.get('prompt_tokens', 0)
    output_tokens = usage.get('completion_tokens', 0)
    cache_hit = usage.get('prompt_cache_hit_tokens', 0)
    
    # Cache 命中的 token 不计入输入费用
    billable_input = input_tokens - cache_hit
    
    cost = (
        billable_input * price['input'] / 1_000_000 +
        output_tokens * price['output'] / 1_000_000 +
        cache_hit * price['cache_hit'] / 1_000_000
    )
    
    return cost

def process_document(file_path, model):
    """处理单个文档"""
    filename = os.path.basename(file_path)
    content = read_document(file_path)
    
    print(f"   📄 处理：{filename[:50]}...")
    
    start_time = time.time()
    result = call_deepseek(model, content)
    elapsed = time.time() - start_time
    
    if result:
        usage = result.get('usage', {})
        summary = result.get('choices', [{}])[0].get('message', {}).get('content', '')
        cost = calculate_cost(usage, model)
        
        return {
            "file": filename,
            "success": True,
            "usage": usage,
            "cost": cost,
            "elapsed": elapsed,
            "summary": summary
        }
    else:
        return {
            "file": filename,
            "success": False,
            "error": "API 调用失败"
        }

def main():
    """主函数"""
    print("="*70)
    print("🎓 DeepSeek 文献批量总结工具")
    print("="*70)
    print(f"\n📂 输入目录：{INPUT_DIR}")
    print(f"📂 输出目录：{OUTPUT_DIR}")
    print(f"🤖 测试模型：{', '.join(MODELS)}\n")
    
    # 创建输出目录
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    # 获取文件列表
    md_files = get_md_files(INPUT_DIR)
    print(f"📊 找到 {len(md_files)} 个 Markdown 文件\n")
    
    # 限制测试文件数量（可以先测试少量）
    test_limit = None  # 修改为 0 或 None 处理全部
    if test_limit and test_limit > 0:
        md_files = md_files[:test_limit]
        print(f"⚠️  测试模式：仅处理前 {test_limit} 个文件\n")
    
    # 统计总计
    stats = {model: {"total_cost": 0, "total_input": 0, "total_output": 0, 
                     "total_cache": 0, "success": 0, "failed": 0, "time": 0} 
             for model in MODELS}
    
    results = {model: [] for model in MODELS}
    
    # 逐个处理
    for i, file_path in enumerate(md_files, 1):
        print(f"[{i}/{len(md_files)}] 📄 {os.path.basename(file_path)[:40]}...")
        
        for model in MODELS:
            result = process_document(file_path, model)
            results[model].append(result)
            
            if result['success']:
                stats[model]['success'] += 1
                stats[model]['total_cost'] += result['cost']
                stats[model]['total_input'] += result['usage'].get('prompt_tokens', 0)
                stats[model]['total_output'] += result['usage'].get('completion_tokens', 0)
                stats[model]['total_cache'] += result['usage'].get('prompt_cache_hit_tokens', 0)
                stats[model]['time'] += result['elapsed']
                
                # 保存总结
                output_file = os.path.join(OUTPUT_DIR, f"{result['file'][:-3]}_{model.replace('-', '_')}_summary.md")
                with open(output_file, 'w', encoding='utf-8') as f:
                    f.write(f"# 文献总结\n\n")
                    f.write(f"**模型**: {model}\n")
                    f.write(f"**处理时间**: {result['elapsed']:.2f}秒\n")
                    f.write(f"**Token 使用**: 输入={result['usage'].get('prompt_tokens', 0)}, ")
                    f.write(f"输出={result['usage'].get('completion_tokens', 0)}, ")
                    f.write(f"Cache 命中={result['usage'].get('prompt_cache_hit_tokens', 0)}\n")
                    f.write(f"**花费**: ${result['cost']:.6f} USD\n\n")
                    f.write(f"---\n\n")
                    f.write(result['summary'])
                
                print(f"   ✅ {model}: {result['cost']:.6f} USD, {result['elapsed']:.2f}s")
            else:
                stats[model]['failed'] += 1
                print(f"   ❌ {model}: {result.get('error', '未知错误')}")
            
            time.sleep(1)  # 避免限流
        
        print()
    
    # 打印总结报告
    print("="*70)
    print("📊 统计报告")
    print("="*70)
    
    for model in MODELS:
        s = stats[model]
        print(f"\n🤖 {model}")
        print(f"   成功：{s['success']}, 失败：{s['failed']}")
        print(f"   输入 Token: {s['total_input']:,}")
        print(f"   输出 Token: {s['total_output']:,}")
        print(f"   Cache 命中：{s['total_cache']:,}")
        print(f"   总花费：${s['total_cost']:.4f} USD")
        print(f"   平均时间：{s['time']/max(s['success'], 1):.2f}秒/篇")
    
    # 保存统计报告
    report = {
        "timestamp": datetime.now().isoformat(),
        "files_processed": len(md_files),
        "models": MODELS,
        "stats": stats
    }
    
    report_file = os.path.join(OUTPUT_DIR, "processing_stats.json")
    with open(report_file, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    
    print(f"\n💾 报告已保存：{report_file}")
    print("="*70)

if __name__ == "__main__":
    main()