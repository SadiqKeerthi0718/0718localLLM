"""Bounded hierarchical, multi-query retrieval over existing page-attributed chunks."""
from collections import defaultdict
from dataclasses import replace
import re

STOP=set("what when where which how why does explain describe compare between and the for with about from this that have are was were".split())


def terms(text):
    return set(re.findall(r"\w{3,}",text.casefold()))-STOP


def facets(question):
    parts=re.split(r"\s+(?:and|versus|vs\.?|then)\s+|[;?]\s*",question,flags=re.I)
    return [question]+[p.strip() for p in parts if p.strip()!=question and len(terms(p))>=2][:2]


def retrieve(question, hybrid, primary, limit=8, reranker=None):
    from .live import current
    queries=facets(question)
    rankings=[list(primary)]
    for query in queries[1:]:
        if current.get():current.get().check()
        rankings.append(hybrid.retrieve(query,final_top_k=5))
    scores=defaultdict(float);items={}
    for index,rows in enumerate(rankings):
        for rank,item in enumerate(rows,1):
            scores[item.chunk_id]+=(1.3 if index==0 else 1)/(20+rank)
            items[item.chunk_id]=item
    order=sorted(scores,key=lambda k:-scores[k])
    reranked=False
    if reranker and order:
        try:
            from src.retrieval.hybrid_retriever import HybridSearchResult
            batch=[HybridSearchResult(k,scores[k],items[k].text,items[k].metadata) for k in order[:12]]
            ranked=reranker.rerank(question,batch,top_k=len(batch))
            order=[x.chunk_id for x in ranked]+[k for k in order if k not in {x.chunk_id for x in ranked}]
            reranked=bool(ranked)
        except (RuntimeError,OSError,ValueError):
            pass
    # Page-level index is derived from the existing index, so older PDFs need no re-ingestion.
    pages=defaultdict(list)
    for item in hybrid.coverage_entries:
        pages[(item.metadata["document_id"],item.metadata["page_number"])].append(item)
    selected=[];seen=set()
    def add(item):
        if item.chunk_id not in seen and len(selected)<limit:
            selected.append(item);seen.add(item.chunk_id)
    for rows in rankings:
        if rows:add(rows[0])
    for key in order:
        if len(selected)>=max(1,limit-2):break
        add(items[key])
    query_terms=terms(question)
    neighbors=[]
    for item in selected[:4]:
        doc,page=item.metadata["document_id"],item.metadata["page_number"]
        for number in (page,page-1,page+1):
            for candidate in pages.get((doc,number),[]):
                if candidate.chunk_id in seen:continue
                overlap=len(terms(candidate.text)&query_terms)
                if overlap:neighbors.append((overlap,number==page,candidate))
    for _,_,item in sorted(neighbors,key=lambda row:(-row[0],-int(row[1]))):add(item)
    for key in order:add(items[key])
    return selected,dict(queries=len(queries),pages=len({(x.metadata["document_id"],x.metadata["page_number"]) for x in selected}),expanded_neighbors=sum(x.chunk_id not in items for x in selected),advanced_reranked=reranked)
