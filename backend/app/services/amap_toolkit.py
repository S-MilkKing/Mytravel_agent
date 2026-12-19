"""把高德 MCP 查询注册为 LangChain 工具，并按工作流节点分配。"""

from langchain_core.tools import BaseTool, BaseToolkit, StructuredTool
from pydantic import PrivateAttr

from ..models.schemas import Location

_NODE_TOOLS = {
    "visits": ("search_pois",),
    "hotel": ("search_pois",),
    "dining": ("search_pois",),
    "stay": ("search_pois",),
    "weather": ("forecast",),
    "hotel_backfill": ("search_nearby",),
}


class AmapToolkit(BaseToolkit):
    """对现有 MCP 适配器做参数校验和工具分组。"""

    _tools: dict[str, BaseTool] = PrivateAttr()

    def __init__(self, backend):
        super().__init__()

        def search_pois(city: str, keywords: str, limit: int = 12) -> list[dict]:
            """按城市和关键词搜索高德 POI，并补充候选详情。"""
            return backend.search_pois(city, keywords, limit)

        def search_nearby(location: Location, keywords: str) -> list[dict]:
            """按坐标搜索附近住宿，并补充候选详情。"""
            return backend.search_nearby(location, keywords)

        def forecast(city: str) -> list[dict]:
            """查询指定城市的高德天气预报。"""
            return backend.forecast(city)

        tools = [StructuredTool.from_function(func) for func in (search_pois, search_nearby, forecast)]
        self._tools = {tool.name: tool for tool in tools}

    def get_tools(self) -> list[BaseTool]:
        return list(self._tools.values())

    def tools_for(self, node: str) -> dict[str, BaseTool]:
        """仅返回指定节点分配到的工具。"""
        return {name: self._tools[name] for name in _NODE_TOOLS.get(node, ())}
