#!/usr/bin/env python3
"""Convert omp session JSONL to readable Markdown"""
import json
import sys
from pathlib import Path

session_file = Path(r"C:\Users\Hasan\.omp\agent\sessions\--G--Project-Insite-Auto_annotate--\2026-11-03T12-59-58-071Z_01a1a17e-b4f7-749f-acc1-a9f38439ea66.jsonl")
output_file = Path(r"G:\Project\Insite\Auto_annotate\docs\archive\session-01a1a17e-vllm-setup.md")

md = []
md.append("# vLLM Setup Session — 01a1a17e")
md.append("")
md.append("**Date:** 2026-11-03")  
md.append("**Topic:** SSH + vLLM Verification System Setup for megabeast")
md.append("")
md.append("---")
md.append("")

with open(session_file, 'r', encoding='utf-8') as f:
    for line in f:
        try:
            obj = json.loads(line.strip())
            if obj.get('type') == 'message' and 'message' in obj:
                msg = obj['message']
                role = msg.get('role', 'unknown')
                
                if role == 'user':
                    prefix = "👤 **You**"
                elif role == 'assistant':
                    prefix = "🤖 **Assistant**"
                elif role == 'toolResult':
                    prefix = "🔧 **Tool Result**"
                else:
                    continue
                
                # Extract text content
                content_list = msg.get('content', [])
                texts = []
                for item in content_list:
                    if isinstance(item, dict) and item.get('type') == 'text':
                        texts.append(item.get('text', ''))
                
                content = '\n\n'.join(texts) if texts else '(tool call or no text)'
                
                # Clean up content
                content = content.replace('````', '```')  # Fix nested code blocks
                
                md.append(f"## {prefix}")
                md.append("")
                md.append(content)
                md.append("")
                md.append("---")
                md.append("")
                
        except json.JSONDecodeError:
            continue
        except Exception as e:
            continue

# Write output
output_file.write_text('\n'.join(md), encoding='utf-8')
print(f"✅ Saved to: {output_file}")
print(f"   Lines: {len(md)}")