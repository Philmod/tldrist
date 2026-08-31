"""Unit tests for services."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tldrist.clients.article import Article
from tldrist.clients.gemini import GeminiClient
from tldrist.services.summarizer import SummarizerService, ProcessedArticle
from tldrist.services.digest import DigestService
from tldrist.services.podcast import PodcastService


class TestSummarizerService:
    """Tests for SummarizerService."""

    @pytest.fixture
    def mock_gemini(self) -> MagicMock:
        """Create a mock Gemini client."""
        client = MagicMock(spec=GeminiClient)
        client.summarize_article = AsyncMock(return_value="This is a summary.")
        return client

    @pytest.fixture
    def service(self, mock_gemini: MagicMock) -> SummarizerService:
        """Create a service with mock client."""
        return SummarizerService(mock_gemini)

    async def test_summarize(self, service: SummarizerService, mock_gemini: MagicMock) -> None:
        """Should generate summary for article."""
        article = Article(
            url="https://example.com",
            title="Test Article",
            content="Article content here.",
            word_count=100,
        )

        result = await service.summarize("task-123", article)

        assert result.task_id == "task-123"
        assert result.url == "https://example.com"
        assert result.title == "Test Article"
        assert result.summary == "This is a summary."
        mock_gemini.summarize_article.assert_called_once()

    def test_format_task_description(self, service: SummarizerService) -> None:
        """Should format summary as task description."""
        processed = ProcessedArticle(
            task_id="123",
            url="https://example.com",
            title="Test",
            summary="This is the summary.",
            processed_at=datetime(2024, 1, 15, 12, 0, 0, tzinfo=timezone.utc),
        )

        description = service.format_task_description(processed)

        assert "## Summary" in description
        assert "This is the summary." in description
        assert "2024-01-15" in description
        assert "TL;DRist" in description


class TestDigestService:
    """Tests for DigestService."""

    @pytest.fixture
    def mock_gemini(self) -> MagicMock:
        """Create a mock Gemini client."""
        client = MagicMock(spec=GeminiClient)
        client.generate_digest_intro = AsyncMock(
            return_value="This week's digest covers interesting topics."
        )
        return client

    @pytest.fixture
    def service(self, mock_gemini: MagicMock) -> DigestService:
        """Create a service with mock client."""
        return DigestService(mock_gemini)

    async def test_compose_digest_empty(self, service: DigestService) -> None:
        """Should handle empty article list."""
        subject, html = await service.compose_digest([])

        assert "tl;drist reading digest" in subject
        assert "No articles were found" in html

    async def test_compose_digest_with_articles(
        self, service: DigestService, mock_gemini: MagicMock
    ) -> None:
        """Should compose digest with articles."""
        articles = [
            ProcessedArticle(
                task_id="1",
                url="https://example.com/1",
                title="Article One",
                summary="Summary of article one.",
                processed_at=datetime.now(timezone.utc),
            ),
            ProcessedArticle(
                task_id="2",
                url="https://example.com/2",
                title="Article Two",
                summary="Summary of article two.",
                processed_at=datetime.now(timezone.utc),
            ),
        ]

        subject, html = await service.compose_digest(articles)

        assert "tl;drist reading digest" in subject
        assert "Article One" in html
        assert "Article Two" in html
        assert "Summary of article one." in html
        assert "https://example.com/1" in html
        mock_gemini.generate_digest_intro.assert_called_once()

    async def test_compose_digest_with_web_page_url(
        self, service: DigestService, mock_gemini: MagicMock
    ) -> None:
        """Should include web page link in email when URL provided."""
        articles = [
            ProcessedArticle(
                task_id="1",
                url="https://example.com/1",
                title="Article One",
                summary="Summary of article one.",
                processed_at=datetime.now(timezone.utc),
            ),
        ]

        subject, html = await service.compose_digest(
            articles, web_page_url="https://storage.example.com/digest.html"
        )

        assert "View this digest in your browser" in html
        assert "https://storage.example.com/digest.html" in html

    def test_render_web_html(self, service: DigestService) -> None:
        """Should render web-friendly HTML with Medium-like styling."""
        articles = [
            ProcessedArticle(
                task_id="1",
                url="https://example.com/1",
                title="Article One",
                summary="Summary of article one.",
                processed_at=datetime.now(timezone.utc),
            ),
        ]

        html = service.render_web_html("Welcome to this week's digest.", articles)

        # Check for Medium-like font
        assert "Source Serif 4" in html
        assert "Source Sans 3" in html
        # Check for article content
        assert "Article One" in html
        assert "Summary of article one." in html
        # Check for spacious styling
        assert "line-height: 1.8" in html
        assert "max-width: 680px" in html

    def test_render_web_html_with_podcast(self, service: DigestService) -> None:
        """Should include podcast section in web HTML when URL provided."""
        articles = [
            ProcessedArticle(
                task_id="1",
                url="https://example.com/1",
                title="Article One",
                summary="Summary.",
                processed_at=datetime.now(timezone.utc),
            ),
        ]

        html = service.render_web_html(
            "Intro", articles, podcast_url="https://storage.example.com/podcast.mp3"
        )

        assert "Listen to This Week's Digest" in html
        assert "https://storage.example.com/podcast.mp3" in html


class TestPodcastService:
    """Tests for PodcastService."""

    @pytest.fixture
    def mock_gemini(self) -> MagicMock:
        """Create a mock Gemini client."""
        client = MagicMock(spec=GeminiClient)
        client.generate_content = AsyncMock(return_value="[ALEX]: Hi\n[SAM]: Hello")
        return client

    async def test_generate_script_output_cap_has_headroom(
        self, mock_gemini: MagicMock
    ) -> None:
        """Regression test for the 2026-08-28 digest: the script hit a 4096-token
        cap and the podcast was dropped. The model overshoots the requested word
        count (~2x), so the cap needs generous headroom."""
        service = PodcastService(mock_gemini)
        articles = [
            ProcessedArticle(
                task_id="1",
                url="https://example.com/1",
                title="Article One",
                summary="Summary of article one.",
                processed_at=datetime.now(timezone.utc),
            ),
        ]

        with patch(
            "tldrist.services.podcast.get_settings",
            return_value=MagicMock(podcast_word_min=800, podcast_word_max=1200),
        ):
            script = await service.generate_script(articles)

        assert script == "[ALEX]: Hi\n[SAM]: Hello"
        call_kwargs = mock_gemini.generate_content.call_args.kwargs
        assert call_kwargs["max_output_tokens"] == 16384
