"""Keep the strongest match, then sample across documents and page ranges."""


def diversify(ranked, corpus, limit=5):
    if not ranked:
        return []
    selected = [ranked[0]]
    groups = {}
    for entry in corpus:
        groups.setdefault(entry.metadata["document_id"], []).append(entry)
    # Prefer the highest-ranked available passage from each represented document.
    seen = {selected[0].metadata["document_id"]}
    for item in ranked[1:]:
        key = item.metadata["document_id"]
        if key not in seen and len(selected) < limit:
            selected.append(item)
            seen.add(key)
    if len(groups) == 1 and len(ranked) > 1 and limit > 1:
        selected.append(ranked[1])
    while len(selected) < limit:
        options = []
        for key, entries in groups.items():
            pages = [x.metadata["page_number"] for x in selected if x.metadata["document_id"] == key]
            span = max(1, entries[-1].metadata["page_number"] - entries[0].metadata["page_number"])
            for entry in entries:
                distance = min((abs(entry.metadata["page_number"] - p) / span for p in pages), default=2)
                if distance:
                    options.append(((distance, -len(pages)), entry))
        if not options:
            break
        selected.append(max(options, key=lambda pair: pair[0])[1])
    ids = {x.chunk_id for x in selected}
    return (selected + [x for x in ranked if x.chunk_id not in ids])[:limit]
