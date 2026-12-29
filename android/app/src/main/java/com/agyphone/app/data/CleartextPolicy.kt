package com.agyphone.app.data

import okhttp3.Interceptor
import java.io.IOException
import java.net.Inet4Address
import java.net.Inet6Address
import java.net.InetAddress

/**
 * Enforces that cleartext HTTP/WS traffic is restricted to localhost, RFC1918 LAN,
 * link-local, or Tailscale hosts. Public hosts must use HTTPS/WSS.
 *
 * Android's network_security_config.xml cannot express CIDR ranges like 192.168.0.0/16
 * or 100.64.0.0/10, so this runtime check pairs with network_security_config.xml.
 */
object CleartextPolicy {
    private val IPV4_REGEX = Regex("^(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})$")
    private val IPV6_LITERAL_REGEX = Regex("^[0-9a-fA-F:.]+$")

    val okhttpInterceptor: Interceptor = Interceptor { chain ->
        val url = chain.request().url
        enforce(url.scheme, url.host)
        chain.proceed(chain.request())
    }

    @Throws(IOException::class)
    fun enforce(scheme: String?, host: String?) {
        val s = scheme?.lowercase().orEmpty()
        if (s != "http" && s != "ws") return
        if (!isCleartextAllowedHost(host)) {
            throw IOException(
                "Cleartext $s:// is only allowed for localhost, LAN (RFC1918), or Tailscale hosts; " +
                    "use HTTPS/WSS for ${host.orEmpty()}"
            )
        }
    }

    fun isCleartextAllowedHost(rawHost: String?): Boolean {
        val host = rawHost
            ?.trim()
            ?.removePrefix("[")
            ?.removeSuffix("]")
            ?.substringBefore('%')
            ?.trimEnd('.')
            ?.lowercase()
            .orEmpty()
        if (host.isEmpty()) return false
        if (host == "localhost" || host == "127.0.0.1" || host == "::1") return true
        if (host.endsWith(".ts.net") || host.endsWith(".local") ||
            host.endsWith(".lan") || host.endsWith(".home.arpa")
        ) {
            return true
        }
        // Single-label LAN hostnames (e.g. "desktop-pc")
        if (!host.contains('.') && !host.contains(':')) return true

        val ipv4Match = IPV4_REGEX.matchEntire(host)
        if (ipv4Match != null) {
            val octets = ipv4Match.groupValues.drop(1).map { it.toIntOrNull() ?: return false }
            if (octets.any { it !in 0..255 }) return false
            return isPrivateOrLocalIpv4(octets[0], octets[1])
        }

        if (host.contains(':') && IPV6_LITERAL_REGEX.matches(host)) {
            return runCatching {
                when (val addr = InetAddress.getByName(host)) {
                    is Inet4Address -> {
                        val b = addr.address
                        isPrivateOrLocalIpv4(b[0].toInt() and 0xFF, b[1].toInt() and 0xFF)
                    }
                    is Inet6Address -> {
                        val b = addr.address
                        val first = b[0].toInt() and 0xFF
                        val second = b[1].toInt() and 0xFF
                        addr.isLoopbackAddress ||
                            addr.isLinkLocalAddress ||
                            (first and 0xFE) == 0xFC || // fc00::/7 ULA (includes Tailscale fd7a:...)
                            (first == 0xFE && (second and 0xC0) == 0x80) // fe80::/10
                    }
                    else -> false
                }
            }.getOrDefault(false)
        }

        return false
    }

    private fun isPrivateOrLocalIpv4(a: Int, b: Int): Boolean = when {
        a == 127 -> true // 127.0.0.0/8 loopback
        a == 10 -> true // 10.0.0.0/8 RFC1918 (+ emulator 10.0.2.2)
        a == 172 && b in 16..31 -> true // 172.16.0.0/12 RFC1918
        a == 192 && b == 168 -> true // 192.168.0.0/16 RFC1918
        a == 169 && b == 254 -> true // 169.254.0.0/16 link-local
        a == 100 && b in 64..127 -> true // 100.64.0.0/10 Tailscale CGNAT
        else -> false
    }
}
