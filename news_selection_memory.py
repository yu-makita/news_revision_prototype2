"""Shared selection RAG projection; a selection alone never implies a value/opinion."""
from pinecone_client import save_memory


def save_selection_memory(user_id,session_id,all_news,recommended,selected_value):
    none_selected=selected_value=='__NONE__'
    selected_news_id='' if none_selected else selected_value
    recommended_news_id=recommended.get('news_id','')
    # 提示された全ニュースのタイトル一覧
    presented_titles = [
        str(news.get("title", ""))
        for news in all_news
    ]

    # Pineconeに保存するメタデータ
    memory_metadata = {
        "session_id": session_id,
        "recommended_news_id": recommended_news_id or "",
        "selected_news_id": selected_news_id,
        "none_selected": none_selected,
        "presented_titles": presented_titles,
    }

    if none_selected:
        memory_text = (
            "【ユーザーの選択行動】\n"
            f"提示された{len(all_news)}件のニュースの中から、"
            "ユーザーはどの記事も選択しなかった。\n"
            "これは今回の提示記事群に対する非選択であり、"
            "各記事への興味がないと断定するものではない。\n\n"
            "【提示されたニュース】\n"
            + "\n".join(
                f"{i}. {title}"
                for i, title in enumerate(presented_titles, start=1)
            )
        )
    else:
        selected_news = next(
            news
            for news in all_news
            if news["news_id"] == selected_news_id
        )

        summary_text = (
            selected_news.get("ai_summary")
            or selected_news.get("summary")
            or ""
        )

        memory_text = (
            "【ユーザーの選択行動】\n"
            f"提示された{len(all_news)}件のニュースの中から、"
            "ユーザーがこの記事を選択した。\n"
            "ただし、1回の選択だけで継続的な興味があるとは断定できない。\n\n"
            "【選択したニュース】\n"
            f"タイトル：{selected_news.get('title', '')}\n"
            f"カテゴリ：{selected_news.get('category', '')}\n"
            f"記事概要：{summary_text}"
        )

    save_memory(
        memory_id=f"selection-{session_id}",
        user_id=user_id,
        memory_type="selection",
        text=memory_text,
        metadata=memory_metadata,
    )
