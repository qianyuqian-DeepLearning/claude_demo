import asyncio
import json
import logging
import subprocess
from dataclasses import dataclass
from typing import List, Dict, Any

from claude_agent_sdk import query, ClaudeAgentOptions

# ========== 配置 ==========
@dataclass
class Config:
    repo: str = "qianyuqian-DeepLearning/claude_demo"  # 目标仓库
    pr_limit: int = 5
    diff_max_chars: int = 5000
    max_concurrency: int = 3

CONFIG = Config()

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ========== 执行命令 ==========
def run(cmd: List[str]) -> str:
    """执行 gh 命令并返回输出"""
    result = subprocess.run(
        cmd, capture_output=True, text=True, encoding='utf-8', check=True
    )
    return result.stdout


# ========== 获取 PR ==========
def get_prs() -> List[Dict[str, Any]]:
    """获取最近的 PR 列表"""
    logger.info(f"获取仓库 {CONFIG.repo} 的 PR...")
    output = run([
        "gh", "pr", "list",
        "--repo", CONFIG.repo,
        "--json", "number,title",
        "--limit", str(CONFIG.pr_limit)
    ])
    return json.loads(output)


def get_diff(pr_number: int) -> str:
    """获取 PR 的代码差异"""
    return run(["gh", "pr", "diff", str(pr_number), "--repo", CONFIG.repo])


# ========== AI 审查 ==========
async def review(pr_number: int, diff: str) -> str:
    """让 AI 审查代码差异"""
    prompt = (
        f"审查以下 PR 代码，找出 Bug 和安全问题：\n\n"
        f"```diff\n{diff[:CONFIG.diff_max_chars]}\n```"
    )
    
    review_text = ""
    async for msg in query(
        prompt=prompt,
        options=ClaudeAgentOptions(allowed_tools=["Read"])
    ):
        if hasattr(msg, 'content') and msg.content:
            for block in msg.content:
                if hasattr(block, 'text'):
                    review_text += block.text
    
    return review_text


# ========== 提交评论 ==========
def submit_comment(pr_number: int, text: str) -> None:
    """向 PR 提交审查评论"""
    body = f"## AI 代码审查\n\n{text}\n\n---\n*自动生成*"
    run([
        "gh", "pr", "review", str(pr_number),
        "--repo", CONFIG.repo,
        "--comment", "--body", body
    ])
    logger.info(f"PR #{pr_number} 评论已提交")


# ========== 主流程 ==========
async def main() -> None:
    """并发审查多个 PR"""
    prs = get_prs()
    if not prs:
        logger.info("没有待审查的 PR")
        return
    
    semaphore = asyncio.Semaphore(CONFIG.max_concurrency)
    
    async def process(pr: Dict[str, Any]) -> None:
        num = pr["number"]
        async with semaphore:
            logger.info(f"审查 PR #{num}: {pr['title']}")
            diff = await asyncio.to_thread(get_diff, num)
            result = await review(num, diff)
            
            # 发现 bug 就提交评论
            if "bug" in result.lower():
                logger.warning(f"PR #{num} 发现 Bug！")
                await asyncio.to_thread(submit_comment, num, result)
            else:
                logger.info(f"PR #{num} 通过")
    
    await asyncio.gather(*[process(pr) for pr in prs])
    logger.info("审查完成")


if __name__ == "__main__":
    asyncio.run(main())