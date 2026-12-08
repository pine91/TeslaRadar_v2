from mcp.server.fastmcp import FastMCP

from radar.financials import financial_snapshot
from radar.sources import market_snapshot, news_snapshot

mcp = FastMCP("TeslaRadar")
mcp.tool(description="Read the two latest completed US market sessions and TSLA/index quotes.")(market_snapshot)
mcp.tool(description="Read the past 24 hours of government, economic, and Tesla headlines.")(news_snapshot)

mcp.tool()(financial_snapshot)

if __name__ == "__main__":
    mcp.run(transport="stdio")
