"""Vetted source registry. Data only.

A feed is accepted only if its editorial scope is STEM, it is free to read, and a live fetch
returns current items. Generic news and consumer-gadget outlets are excluded on purpose.
"""

from dataclasses import dataclass
from typing import Literal

Authority = Literal["official", "media", "community"]


@dataclass(frozen=True)
class Feed:
    name: str
    url: str
    category: str
    subcategory: str
    official: bool = False
    authority: Authority = "media"
    discovery_only: bool = False


TAXONOMY: dict[str, tuple[str, ...]] = {
    "tech-news": ("general", "funding"),
    "software": ("dev-news", "platforms-tools", "community"),
    "cloud-infra": ("cloud-providers", "data-platforms", "observability", "hardware-infra"),
    "ai-ml": ("labs", "research-blogs", "ai-news"),
    "security": ("news", "research"),
    "company-engineering": ("consumer-platforms", "enterprise-fintech"),
    "science": ("physics-space", "general-science", "math-cs"),
}


def _feeds(
    category: str,
    subcategory: str,
    rows: list[tuple[str, str]],
    *,
    official: bool = False,
    authority: Authority = "media",
    discovery_only: bool = False,
) -> list[Feed]:
    return [
        Feed(
            name,
            url,
            category,
            subcategory,
            official=official,
            authority="official" if official else authority,
            discovery_only=discovery_only,
        )
        for name, url in rows
    ]


FEEDS: tuple[Feed, ...] = (
    # tech-news
    *_feeds(
        "tech-news",
        "general",
        [
            ("Ars Technica Tech", "https://feeds.arstechnica.com/arstechnica/technology-lab"),
            ("TechCrunch", "https://techcrunch.com/feed/"),
            ("Slashdot", "https://rss.slashdot.org/Slashdot/slashdotMain"),
            ("The Next Web", "https://thenextweb.com/feed/"),
            ("VentureBeat", "https://feeds.feedburner.com/venturebeat/SZYF"),
            ("IEEE Spectrum", "https://spectrum.ieee.org/feeds/feed.rss"),
        ],
    ),
    *_feeds(
        "tech-news",
        "funding",
        [
            ("Crunchbase News", "https://news.crunchbase.com/feed/"),
            ("TechCrunch Venture", "https://techcrunch.com/category/venture/feed/"),
        ],
        discovery_only=True,
    ),
    # software
    *_feeds(
        "software",
        "dev-news",
        [
            ("InfoQ", "https://feed.infoq.com/"),
            ("The Register", "https://www.theregister.com/headlines.atom"),
            ("The New Stack", "https://thenewstack.io/feed/"),
            ("Stack Overflow Blog", "https://stackoverflow.blog/feed/"),
            ("Martin Fowler", "https://martinfowler.com/feed.atom"),
        ],
    ),
    *_feeds(
        "software",
        "platforms-tools",
        [
            ("GitHub Blog", "https://github.blog/feed/"),
            ("GitLab", "https://about.gitlab.com/atom.xml"),
            ("JetBrains", "https://blog.jetbrains.com/feed/"),
            ("Docker", "https://www.docker.com/feed/"),
            ("Chromium", "https://blog.chromium.org/feeds/posts/default"),
            ("Apple WebKit", "https://webkit.org/feed/"),
            ("Microsoft .NET", "https://devblogs.microsoft.com/dotnet/feed/"),
            ("Microsoft TypeScript", "https://devblogs.microsoft.com/typescript/feed/"),
            ("Microsoft Visual Studio", "https://devblogs.microsoft.com/visualstudio/feed/"),
            ("Google Developers", "https://feeds.feedburner.com/GDBcode"),
        ],
        official=True,
    ),
    *_feeds(
        "software",
        "community",
        [("Lobsters", "https://lobste.rs/rss")],
        authority="community",
    ),
    # cloud-infra
    *_feeds(
        "cloud-infra",
        "cloud-providers",
        [
            ("AWS News Blog", "https://aws.amazon.com/blogs/aws/feed/"),
            ("Azure Blog", "https://azure.microsoft.com/en-us/blog/feed/"),
            ("Google Cloud", "https://cloudblog.withgoogle.com/rss/"),
            ("Cloudflare", "https://blog.cloudflare.com/rss/"),
            ("DigitalOcean", "https://www.digitalocean.com/rss/blog.atom"),
            ("Fastly", "https://www.fastly.com/blog_rss.xml"),
            ("Vercel", "https://vercel.com/atom"),
            ("Supabase", "https://supabase.com/rss.xml"),
            ("Red Hat", "https://www.redhat.com/en/rss/blog"),
            ("HashiCorp", "https://www.hashicorp.com/blog/feed.xml"),
        ],
        official=True,
    ),
    *_feeds(
        "cloud-infra",
        "data-platforms",
        [
            ("Databricks", "https://www.databricks.com/feed"),
            ("Snowflake", "https://www.snowflake.com/feed/"),
            ("MongoDB", "https://www.mongodb.com/blog/rss"),
            ("Elastic", "https://www.elastic.co/blog/feed"),
            ("Redis", "https://redis.io/feed/"),
            ("Confluent", "https://www.confluent.io/rss.xml"),
        ],
        official=True,
    ),
    *_feeds(
        "cloud-infra",
        "observability",
        [
            ("Datadog", "https://www.datadoghq.com/blog/engineering/index.xml"),
            ("Grafana Labs", "https://grafana.com/blog/index.xml"),
            ("Sentry", "https://blog.sentry.io/feed.xml"),
        ],
        official=True,
    ),
    *_feeds(
        "cloud-infra",
        "hardware-infra",
        [
            ("NVIDIA Technical Blog", "https://developer.nvidia.com/blog/feed"),
            ("NVIDIA Blog", "https://blogs.nvidia.com/feed/"),
            ("AMD ROCm Blog", "https://rocm.blogs.amd.com/blog/atom.xml"),
            (
                "Google Cloud AI",
                "https://cloudblog.withgoogle.com/products/ai-machine-learning/rss/",
            ),
            (
                "AWS Machine Learning Blog",
                "https://aws.amazon.com/blogs/machine-learning/feed/",
            ),
        ],
        official=True,
    ),
    *_feeds(
        "cloud-infra",
        "hardware-infra",
        [("Data Center Dynamics", "https://www.datacenterdynamics.com/en/rss/")],
        discovery_only=True,
    ),
    # ai-ml
    *_feeds(
        "ai-ml",
        "labs",
        [
            ("OpenAI", "https://openai.com/news/rss.xml"),
            ("Google DeepMind", "https://deepmind.google/blog/rss.xml"),
            ("Hugging Face", "https://huggingface.co/blog/feed.xml"),
            ("Mistral AI", "https://mistral.ai/news/rss"),
        ],
        official=True,
    ),
    *_feeds(
        "ai-ml",
        "research-blogs",
        [
            ("Google Research", "https://research.google/blog/rss/"),
            ("Microsoft Research", "https://www.microsoft.com/en-us/research/feed/"),
            ("IBM Research", "https://research.ibm.com/rss"),
            ("Apple Machine Learning Research", "https://machinelearning.apple.com/rss.xml"),
            ("Amazon Science", "https://www.amazon.science/index.rss"),
        ],
        official=True,
    ),
    *_feeds(
        "ai-ml",
        "ai-news",
        [
            ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
            ("Last Week in AI", "https://lastweekin.ai/feed"),
        ],
    ),
    # security
    *_feeds(
        "security",
        "news",
        [
            ("BleepingComputer", "https://www.bleepingcomputer.com/feed/"),
            ("The Hacker News", "https://feeds.feedburner.com/TheHackersNews"),
            ("Krebs on Security", "https://krebsonsecurity.com/feed/"),
            ("Security Affairs", "https://securityaffairs.com/feed"),
            ("The Register Security", "https://www.theregister.com/security/headlines.atom"),
            ("ZDNet Security", "https://www.zdnet.com/topic/security/rss.xml"),
        ],
    ),
    *_feeds(
        "security",
        "research",
        [("Schneier on Security", "https://www.schneier.com/blog/atom.xml")],
    ),
    *_feeds(
        "security",
        "research",
        [
            (
                "Google Online Security Blog",
                "https://googleonlinesecurity.blogspot.com/atom.xml",
            ),
            ("Cisco Talos", "https://blog.talosintelligence.com/rss/"),
            ("Palo Alto Unit 42", "https://unit42.paloaltonetworks.com/feed/"),
            ("CrowdStrike", "https://www.crowdstrike.com/en-us/blog/feed/"),
        ],
        official=True,
    ),
    # company-engineering
    *_feeds(
        "company-engineering",
        "consumer-platforms",
        [
            ("Netflix", "https://netflixtechblog.com/feed"),
            ("Spotify", "https://engineering.atspotify.com/feed/"),
            ("Airbnb", "https://medium.com/feed/airbnb-engineering"),
            ("Pinterest", "https://medium.com/feed/pinterest-engineering"),
            ("Lyft", "https://eng.lyft.com/feed"),
            ("Instacart", "https://tech.instacart.com/feed"),
            ("Dropbox", "https://dropbox.tech/feed"),
            ("Etsy", "https://codeascraft.com/feed/atom/"),
            ("Discord", "https://discord.com/blog/rss.xml"),
            ("Figma", "https://www.figma.com/blog/feed/atom.xml"),
            ("Canva", "https://www.canva.dev/blog/engineering/feed.xml"),
        ],
        official=True,
    ),
    *_feeds(
        "company-engineering",
        "enterprise-fintech",
        [
            ("Shopify", "https://shopify.engineering/blog.atom"),
            ("Stripe", "https://stripe.dev/blog/feed"),
            ("Salesforce", "https://engineering.salesforce.com/feed/"),
            ("Palantir", "https://blog.palantir.com/feed"),
            ("Meta Engineering", "https://engineering.fb.com/feed/"),
            ("Okta", "https://developer.okta.com/feed.xml"),
            ("Twilio", "https://www.twilio.com/blog/feed"),
        ],
        official=True,
    ),
    # science
    *_feeds(
        "science",
        "physics-space",
        [
            ("NASA", "https://www.nasa.gov/feed/"),
            ("NASA JPL", "https://www.jpl.nasa.gov/feeds/news"),
        ],
        official=True,
    ),
    *_feeds(
        "science",
        "general-science",
        [
            ("Phys.org", "https://phys.org/rss-feed/"),
            ("ScienceDaily", "https://www.sciencedaily.com/rss/all.xml"),
            ("Science News", "https://www.sciencenews.org/feed"),
            ("Nature", "https://www.nature.com/nature.rss"),
            ("Ars Technica Science", "https://feeds.arstechnica.com/arstechnica/science"),
        ],
    ),
    *_feeds(
        "science",
        "math-cs",
        [("Quanta Magazine", "https://www.quantamagazine.org/feed/")],
    ),
)


def feeds_for(category: str | None, subcategory: str | None) -> list[Feed]:
    """Feeds matching the filter, ordered by the taxonomy's category and subcategory order."""
    cat_order = list(TAXONOMY)

    def order(feed: Feed) -> tuple[int, int]:
        return cat_order.index(feed.category), TAXONOMY[feed.category].index(feed.subcategory)

    selected = [
        f
        for f in FEEDS
        if (category is None or f.category == category)
        and (subcategory is None or f.subcategory == subcategory)
    ]
    return sorted(selected, key=order)  # stable: registry order within a subcategory


# Stable releases of the AI tooling the briefing follows. Any owner/repo is also accepted.
GITHUB_RELEASE_REPOS: tuple[str, ...] = (
    "openai/codex",
    "anthropics/claude-code",
    "google-gemini/gemini-cli",
    "huggingface/transformers",
)


# First-party Hugging Face organisations whose newly created model cards count as releases.
MODEL_ORGS: tuple[tuple[str, str], ...] = (
    ("OpenAI", "openai"),
    ("Google", "google"),
    ("Meta Llama", "meta-llama"),
    ("Microsoft", "microsoft"),
    ("NVIDIA", "nvidia"),
    ("Ai2", "allenai"),
    ("Qwen", "Qwen"),
    ("DeepSeek", "deepseek-ai"),
    ("Z.ai / GLM", "zai-org"),
    ("Kimi", "moonshotai"),
    ("MiniMax", "MiniMaxAI"),
    ("Tencent Hunyuan", "Tencent-Hunyuan"),
    ("ByteDance Seed", "ByteDance-Seed"),
    ("StepFun", "stepfun-ai"),
    ("Baichuan", "baichuan-inc"),
    ("01.AI", "01-ai"),
    ("Xiaomi MiMo", "XiaomiMiMo"),
    ("InternLM", "internlm"),
    ("Mistral AI", "mistralai"),
    ("Cohere Labs", "CohereLabs"),
    ("xAI", "xai-org"),
    ("Perplexity", "perplexity-ai"),
    ("Black Forest Labs", "black-forest-labs"),
    ("Stability AI", "stabilityai"),
    ("Amazon", "amazon"),
    ("Meituan LongCat", "meituan-longcat"),
    ("Kuaishou Kolors", "Kwai-Kolors"),
    ("IBM Granite", "ibm-granite"),
    ("Salesforce", "Salesforce"),
    ("Snowflake", "Snowflake"),
    ("Liquid AI", "LiquidAI"),
    ("Nous Research", "NousResearch"),
    ("Cerebras", "cerebras"),
    ("Prime Intellect", "PrimeIntellect"),
    ("OpenBMB / MiniCPM", "openbmb"),
    ("OpenGVLab / InternVL", "OpenGVLab"),
    ("BAAI", "BAAI"),
    ("Ant Ling", "inclusionAI"),
    ("Wan", "Wan-AI"),
    ("Skywork", "Skywork"),
    ("Inception", "inceptionai"),
    ("Together AI", "togethercomputer"),
)


@dataclass(frozen=True)
class Sitemap:
    name: str
    url: str
    include: tuple[str, ...]


# Companies without a stable feed: recent URLs under these paths count as updates.
SITEMAPS: tuple[Sitemap, ...] = (
    Sitemap(
        "Anthropic",
        "https://www.anthropic.com/sitemap.xml",
        ("/news/", "/research/", "/engineering/"),
    ),
)


@dataclass(frozen=True)
class Changelog:
    name: str
    url: str
    parser: Literal["mistral", "qwen"]
    include_prefixes: tuple[str, ...] = ()


# Vendor model changelog pages: first-party and dated, so preferred over media coverage.
MODEL_CHANGELOGS: tuple[Changelog, ...] = (
    Changelog("Mistral AI", "https://docs.mistral.ai/resources/changelogs", "mistral"),
    Changelog(
        "QwenCloud",
        "https://docs.qwencloud.com/changelog/models",
        "qwen",
        ("qwen", "wan"),
    ),
)


@dataclass(frozen=True)
class WatchEntry:
    kind: Literal["model_pages", "product_pages", "industry"]
    name: str
    url: str
    country: str
    category: str = ""


# Official pages with no stable feed. Listed for the model to read via fetch_page; nothing
# here is fetched automatically.
WATCHLIST: tuple[WatchEntry, ...] = (
    WatchEntry(
        "model_pages",
        "OpenAI Model Release Notes",
        "https://help.openai.com/en/articles/9624314-model-release-notes",
        "US",
        "",
    ),
    WatchEntry("model_pages", "Anthropic News", "https://www.anthropic.com/news", "US", ""),
    WatchEntry(
        "model_pages",
        "Gemini API Release Notes",
        "https://ai.google.dev/gemini-api/docs/changelog",
        "US",
        "",
    ),
    WatchEntry("model_pages", "xAI News", "https://x.ai/news", "US", ""),
    WatchEntry(
        "model_pages",
        "Microsoft Foundry Models",
        "https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/models-from-partners",
        "US",
        "",
    ),
    WatchEntry("model_pages", "NVIDIA Models", "https://build.nvidia.com/models", "US", ""),
    WatchEntry("model_pages", "Qwen Blog", "https://qwen.ai/blog", "CN", ""),
    WatchEntry(
        "model_pages", "DeepSeek API Updates", "https://api-docs.deepseek.com/updates/", "CN", ""
    ),
    WatchEntry(
        "model_pages",
        "Z.ai New Releases",
        "https://docs.bigmodel.cn/cn/update/new-releases",
        "CN",
        "",
    ),
    WatchEntry(
        "model_pages",
        "Kimi What's New",
        "https://www.kimi.com/code/docs/kimi-code/whats-new.html",
        "CN",
        "",
    ),
    WatchEntry(
        "model_pages",
        "MiniMax Model Releases",
        "https://platform.minimaxi.com/docs/release-notes/models",
        "CN",
        "",
    ),
    WatchEntry("model_pages", "MiniMax Research", "https://www.minimaxi.com/news", "CN", ""),
    WatchEntry("model_pages", "Tencent Hunyuan", "https://hunyuan.tencent.com/", "CN", ""),
    WatchEntry(
        "model_pages", "ByteDance Seed Blog", "https://seed.bytedance.com/en/blog", "CN", ""
    ),
    WatchEntry("model_pages", "StepFun", "https://www.stepfun.com/", "CN", ""),
    WatchEntry("model_pages", "Baidu ERNIE", "https://wenxin.baidu.com/", "CN", ""),
    WatchEntry(
        "model_pages",
        "Huawei Pangu",
        "https://www.huaweicloud.com/intl/en-us/product/pangu.html",
        "CN",
        "",
    ),
    WatchEntry("model_pages", "iFLYTEK Spark", "https://xinghuo.xfyun.cn/", "CN", ""),
    WatchEntry("model_pages", "SenseTime News", "https://www.sensetime.com/cn/news", "CN", ""),
    WatchEntry(
        "product_pages",
        "Claude Code Changelog",
        "https://code.claude.com/docs/en/changelog",
        "US",
        "AI coding",
    ),
    WatchEntry(
        "product_pages", "Cursor Changelog", "https://cursor.com/changelog", "US", "AI coding"
    ),
    WatchEntry(
        "product_pages",
        "Grok Release Notes",
        "https://docs.x.ai/developers/release-notes",
        "US",
        "model/product",
    ),
    WatchEntry(
        "product_pages",
        "Perplexity Changelog",
        "https://docs.perplexity.ai/docs/resources/changelog",
        "US",
        "search/model",
    ),
    WatchEntry(
        "product_pages",
        "GitHub Copilot Changelog",
        "https://github.blog/changelog/label/copilot/",
        "US",
        "AI coding",
    ),
    WatchEntry("product_pages", "Cognition Blog", "https://cognition.com/blog", "US", "agent"),
    WatchEntry(
        "product_pages", "Replit Updates", "https://docs.replit.com/updates", "US", "AI coding"
    ),
    WatchEntry("product_pages", "Amazon Nova", "https://aws.amazon.com/nova/", "US", "model"),
    WatchEntry("product_pages", "Runway News", "https://runway.com/news", "US", "video model"),
    WatchEntry(
        "product_pages",
        "Stability AI News",
        "https://stability.ai/news-updates",
        "US",
        "image model",
    ),
    WatchEntry(
        "product_pages", "Black Forest Labs Blog", "https://bfl.ai/blog", "US", "image model"
    ),
    WatchEntry(
        "product_pages",
        "Midjourney Updates",
        "https://updates.midjourney.com/",
        "US",
        "image model",
    ),
    WatchEntry("product_pages", "Luma News", "https://lumalabs.ai/news", "US", "video model"),
    WatchEntry("product_pages", "Pika", "https://pika.art/", "US", "video model"),
    WatchEntry(
        "product_pages",
        "Adobe Firefly",
        "https://helpx.adobe.com/firefly/whats-new.html",
        "US",
        "creative model",
    ),
    WatchEntry(
        "product_pages", "Together AI Blog", "https://www.together.ai/blog", "US", "model platform"
    ),
    WatchEntry("product_pages", "Manus Blog", "https://manus.im/blog", "CN", "agent"),
    WatchEntry("product_pages", "Kling AI", "https://kling.ai/", "CN", "video model"),
    WatchEntry("product_pages", "Vidu", "https://www.vidu.com/", "CN", "video model"),
    WatchEntry(
        "product_pages",
        "Baidu MeDo",
        "https://intl.cloud.baidu.com/en/doc/MIAODA/index.html",
        "CN",
        "AI app builder",
    ),
    WatchEntry("product_pages", "Meituan LongCat", "https://longcat.chat/", "CN", "model"),
    WatchEntry("product_pages", "IBM Granite", "https://www.ibm.com/granite", "US", "model"),
    WatchEntry(
        "product_pages",
        "Salesforce AI Research",
        "https://www.salesforce.com/ai-research/",
        "US",
        "model research",
    ),
    WatchEntry(
        "product_pages",
        "Snowflake Cortex",
        "https://www.snowflake.com/en/product/features/cortex/",
        "US",
        "model/platform",
    ),
    WatchEntry(
        "product_pages", "Liquid AI Models", "https://www.liquid.ai/news/models", "US", "model"
    ),
    WatchEntry("product_pages", "Nous Research", "https://nousresearch.com/", "US", "open model"),
    WatchEntry(
        "product_pages",
        "Cerebras Blog",
        "https://www.cerebras.ai/blog",
        "US",
        "model/infrastructure",
    ),
    WatchEntry(
        "product_pages",
        "Prime Intellect Blog",
        "https://www.primeintellect.ai/blog",
        "US",
        "open model",
    ),
    WatchEntry(
        "product_pages",
        "ElevenLabs Changelog",
        "https://elevenlabs.io/docs/changelog",
        "US",
        "audio model",
    ),
    WatchEntry(
        "product_pages", "Ideogram Updates", "https://ideogram.ai/features/", "US", "image model"
    ),
    WatchEntry("product_pages", "Suno Blog", "https://suno.com/blog", "US", "music model"),
    WatchEntry(
        "product_pages",
        "Inception",
        "https://www.inceptionlabs.ai/",
        "US",
        "diffusion language model",
    ),
    WatchEntry(
        "product_pages",
        "OpenRouter Changelog",
        "https://openrouter.ai/changelog",
        "US",
        "model platform",
    ),
    WatchEntry("product_pages", "OpenBMB", "https://www.openbmb.cn/", "CN", "open model"),
    WatchEntry("product_pages", "BAAI", "https://www.baai.ac.cn/zh-cn/", "CN", "model research"),
    WatchEntry("product_pages", "Ant Ling", "https://inclusion.ai/", "CN", "model"),
    WatchEntry("product_pages", "Wan", "https://wan.video/", "CN", "video model"),
    WatchEntry("product_pages", "Skywork", "https://skywork.ai/", "CN", "model"),
    WatchEntry(
        "industry", "AMD Newsroom", "https://www.amd.com/en/newsroom.html", "US", "infrastructure"
    ),
    WatchEntry("industry", "TSMC News", "https://pr.tsmc.com/english/news", "TW", "infrastructure"),
    WatchEntry("industry", "AWS What's New", "https://aws.amazon.com/new/", "US", "infrastructure"),
    WatchEntry(
        "industry",
        "Azure Updates",
        "https://azure.microsoft.com/en-us/updates/",
        "US",
        "infrastructure",
    ),
    WatchEntry("industry", "机器之心", "https://www.jiqizhixin.com/", "CN", "applications"),
    WatchEntry("industry", "36Kr", "https://36kr.com/", "CN", "capital"),
    WatchEntry("industry", "IT桔子", "https://www.itjuzi.com/", "CN", "capital"),
    WatchEntry("industry", "SEC EDGAR", "https://www.sec.gov/search-filings", "US", "capital"),
    WatchEntry("industry", "HKEXnews", "https://www1.hkexnews.hk/", "CN", "capital"),
    WatchEntry(
        "industry", "Dealroom Signals", "https://dealroom.co/api/live-signals", "GLOBAL", "capital"
    ),
)


# Canonical hosts that watchlist pages are known to redirect to (checked 2026-11-26). fetch_page
# follows a redirect only if the target host is on the watchlist or in this set.
REDIRECT_HOSTS: frozenset[str] = frozenset(
    {
        "aistudio.google.com",  # ai.google.dev
        "platform.minimax.cn",  # platform.minimaxi.com
        "www.minimax.cn",  # www.minimaxi.com
        "openbmb.cn",  # www.openbmb.cn
        "newsroom.amd.com",  # www.amd.com
        "www.hkexnews.hk",  # www1.hkexnews.hk
    }
)
