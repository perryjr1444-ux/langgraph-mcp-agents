FROM langchain/langgraph-api:3.11-wolfi



# -- Adding local package . --
ADD . /deps/langgraph-mcp-agent
# -- End of local package . --

# -- Installing all local dependencies --
RUN for dep in /deps/*; do             echo "Installing $dep";             if [ -d "$dep" ]; then                 echo "Installing $dep";                 (cd "$dep" && PYTHONDONTWRITEBYTECODE=1 uv pip install --system --no-cache-dir -c /api/constraints.txt .);             fi;         done
# -- End of local dependencies install --
ENV LANGGRAPH_STORE='{"index": {"dims": 384, "embed": "huggingface:sentence-transformers/all-MiniLM-L6-v2"}, "ttl": {"refresh_on_read": true, "default_ttl": 43200, "sweep_interval_minutes": 60}}'
ENV LANGSERVE_GRAPHS='{"agent": "/deps/langgraph-mcp-agent/src/agent/graph.py:graph", "code_analysis": "/deps/langgraph-mcp-agent/src/agents/code_analysis.py:code_analysis_graph", "research": "/deps/langgraph-mcp-agent/src/agents/research.py:research_graph", "workflow": "/deps/langgraph-mcp-agent/src/agents/workflow.py:workflow_graph", "knowledge": "/deps/langgraph-mcp-agent/src/agents/knowledge.py:knowledge_graph", "redteam": "/deps/langgraph-mcp-agent/src/agents/redteam.py:redteam_graph"}'



# -- Ensure user deps didn't inadvertently overwrite langgraph-api
RUN mkdir -p /api/langgraph_api /api/langgraph_runtime /api/langgraph_license && touch /api/langgraph_api/__init__.py /api/langgraph_runtime/__init__.py /api/langgraph_license/__init__.py
RUN PYTHONDONTWRITEBYTECODE=1 uv pip install --system --no-cache-dir --no-deps -e /api
# -- End of ensuring user deps didn't inadvertently overwrite langgraph-api --
# -- Removing build deps from the final image ~<:===~~~ --
RUN pip uninstall -y pip setuptools wheel
RUN rm -rf /usr/local/lib/python*/site-packages/pip* /usr/local/lib/python*/site-packages/setuptools* /usr/local/lib/python*/site-packages/wheel* && find /usr/local/bin -name "pip*" -delete || true
RUN rm -rf /usr/lib/python*/site-packages/pip* /usr/lib/python*/site-packages/setuptools* /usr/lib/python*/site-packages/wheel* && find /usr/bin -name "pip*" -delete || true
RUN uv pip uninstall --system pip setuptools wheel && rm /usr/bin/uv /usr/bin/uvx

WORKDIR /deps/langgraph-mcp-agent