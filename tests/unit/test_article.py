"""Unit tests for Article fetcher."""

import fitz  # PyMuPDF
import httpx
import pytest
import respx
from httpx import Response

from tldrist.clients.article import Article, ArticleFetcher, FetchError, PdfContent


def _make_pdf_bytes(title: str | None = None) -> bytes:
    """Build a minimal in-memory PDF, optionally with a metadata title."""
    doc = fitz.open()
    doc.new_page()
    if title is not None:
        doc.set_metadata({"title": title})
    return doc.tobytes()


class TestArticle:
    """Tests for Article data class."""

    def test_is_valid_with_enough_content(self) -> None:
        """Should be valid when word count is >= 50."""
        article = Article(
            url="https://example.com",
            title="Test",
            content=" ".join(["word"] * 50),
            word_count=50,
        )
        assert article.is_valid is True

    def test_is_invalid_with_little_content(self) -> None:
        """Should be invalid when word count is < 50."""
        article = Article(
            url="https://example.com",
            title="Test",
            content="short content",
            word_count=2,
        )
        assert article.is_valid is False


class TestArticleFetcher:
    """Tests for ArticleFetcher."""

    @pytest.fixture
    def fetcher(self) -> ArticleFetcher:
        """Create a test fetcher."""
        return ArticleFetcher()

    @respx.mock
    async def test_fetch_success(self, fetcher: ArticleFetcher) -> None:
        """Should fetch and extract article content."""
        html = """
        <!DOCTYPE html>
        <html>
        <head><title>Test Article</title></head>
        <body>
        <article>
        <h1>Test Article Title</h1>
        <p>This is a test article with enough content to pass the minimum word count.
        We need at least fifty words to be considered valid content for summarization.
        Here is some more text to ensure we have enough words in this test article.
        The content extraction should work correctly with this HTML structure.
        Testing the article fetcher with realistic content is important.</p>
        </article>
        </body>
        </html>
        """
        respx.get("https://example.com/article").mock(
            return_value=Response(200, text=html)
        )

        article = await fetcher.fetch("https://example.com/article")
        assert article is not None
        assert article.word_count >= 50
        await fetcher.close()

    @respx.mock
    async def test_fetch_403_raises_fetch_error(self, fetcher: ArticleFetcher) -> None:
        """Should raise FetchError with HTTP 403 reason on 403."""
        respx.get("https://example.com/blocked").mock(
            return_value=Response(403)
        )

        with pytest.raises(FetchError, match="HTTP 403"):
            await fetcher.fetch("https://example.com/blocked")
        await fetcher.close()

    @respx.mock
    async def test_fetch_404_raises_fetch_error(self, fetcher: ArticleFetcher) -> None:
        """Should raise FetchError on 404."""
        respx.get("https://example.com/missing").mock(
            return_value=Response(404)
        )

        with pytest.raises(FetchError, match="HTTP 404"):
            await fetcher.fetch("https://example.com/missing")
        await fetcher.close()

    @respx.mock
    async def test_fetch_timeout_raises_fetch_error(self, fetcher: ArticleFetcher) -> None:
        """Should raise FetchError on timeout."""
        respx.get("https://example.com/slow").mock(
            side_effect=httpx.TimeoutException("timeout")
        )

        with pytest.raises(FetchError, match="timeout"):
            await fetcher.fetch("https://example.com/slow")
        await fetcher.close()

    @respx.mock
    async def test_fetch_pdf_returns_pdf_content(self, fetcher: ArticleFetcher) -> None:
        """A URL serving application/pdf should yield PdfContent, not go down
        the HTML path (which used to fail with 'content extraction failed')."""
        pdf_bytes = _make_pdf_bytes(title="Claude Shannon's Cycles")
        respx.get("https://cs.example.edu/papers/claude-cycles.pdf").mock(
            return_value=Response(
                200, content=pdf_bytes, headers={"content-type": "application/pdf"}
            )
        )

        result = await fetcher.fetch("https://cs.example.edu/papers/claude-cycles.pdf")

        assert isinstance(result, PdfContent)
        assert result.title == "Claude Shannon's Cycles"
        assert result.pdf_bytes == pdf_bytes
        await fetcher.close()

    @respx.mock
    async def test_fetch_pdf_title_falls_back_to_filename(self, fetcher: ArticleFetcher) -> None:
        """A PDF without a metadata title should be titled after its filename."""
        pdf_bytes = _make_pdf_bytes(title=None)
        respx.get("https://proceedings.example.org/2024/0890.pdf").mock(
            return_value=Response(
                200, content=pdf_bytes, headers={"content-type": "application/pdf"}
            )
        )

        result = await fetcher.fetch("https://proceedings.example.org/2024/0890.pdf")

        assert isinstance(result, PdfContent)
        assert result.title == "0890.pdf"
        await fetcher.close()

    @respx.mock
    async def test_fetch_short_content_raises_fetch_error(self, fetcher: ArticleFetcher) -> None:
        """Should raise FetchError when content extraction fails."""
        html = """
        <!DOCTYPE html>
        <html><body><p>Too short.</p></body></html>
        """
        respx.get("https://example.com/short").mock(
            return_value=Response(200, text=html)
        )

        with pytest.raises(FetchError, match="content extraction failed"):
            await fetcher.fetch("https://example.com/short")
        await fetcher.close()
