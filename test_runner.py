from core.manager import InstanceManager
from core.models import ProxyConfig


urls = [
    "https://google.com",
    "https://youtube.com",
    "https://wikipedia.org",
]


proxy_a = ProxyConfig(
    type="socks5",
    host="127.0.0.1",
    port=10808,
)


proxy_b = ProxyConfig(
    type="socks5",
    host="127.0.0.1",
    port=10809,
)


proxies = [
    proxy_a,
    None,
    proxy_b,
]


manager = InstanceManager()


instances = manager.create_instances(
    urls=urls,
    total_requests=2,
    min_wait=2,
    max_wait=5,
    random_wait=True,
    proxies=proxies,
)


print("Created instances:")
print()

print("\nStarting all instances...\n")

futures = manager.start_all()

for name, future in futures.items():
    try:
        future.result()
        print(f"{name} completed")
    except Exception as error:
        print(f"{name} failed: {error}")


manager.shutdown()

for instance in instances:
    print(
        instance.config.name,
        "→",
        instance.config.url,
        "→",
        instance.config.proxy,
    )