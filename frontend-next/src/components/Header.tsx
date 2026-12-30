"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, useCallback, useRef } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { ArrowUpRight, ChevronDown } from "lucide-react";
import { useAuth } from "@/lib/AuthContext";
import { ROLE_LABEL, type UserRole } from "@/lib/auth";
import ThemeToggle from "@/components/ThemeToggle";
import { getAppDashboardUrl } from "@/lib/domain";
import { SOLUTIONS_COLUMNS, SOLUTIONS_LIST } from "@/lib/solutionsData";
import BrandLogo from "@/components/BrandLogo";
import BrandEntry from "@/components/BrandEntry";

interface NavLink {
  href: string;
  label: string;
}

const DASHBOARD_HREF: Record<UserRole, string> = {
  creator: "/dashboard",
  brand: "/brands/dashboard",
  clipper: "/clippers/dashboard",
};

const navPillClass = (active: boolean) =>
  `inline-flex min-h-9 items-center justify-center gap-1.5 whitespace-nowrap rounded-full px-4 text-sm font-medium transition-all focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#2546D8]/60 ${active
    ? "bg-[#141519] text-[#FAF8F3] shadow-[0_2px_8px_rgba(20,21,25,0.16)]"
    : "text-[#4B5260] hover:bg-[#141519]/[0.06] hover:text-[#141519]"
  }`;

export default function Header() {
  const pathname = usePathname();
  const router = useRouter();
  const [menuOpen, setMenuOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [solutionsOpen, setSolutionsOpen] = useState(false);
  const [mobileSolutionsOpen, setMobileSolutionsOpen] = useState(false);
  const dropdownTimeoutRef = useRef<NodeJS.Timeout | null>(null);
  const { user, logout } = useAuth();
  const closeMenu = useCallback(() => {
    setMenuOpen(false);
    setSolutionsOpen(false);
  }, []);
  const closeUserMenu = useCallback(() => setUserMenuOpen(false), []);

  // Hide the global website header completely on Studio Dashboard, Editor, and Onboarding
  if (pathname?.startsWith("/dashboard") || pathname?.startsWith("/edit") || pathname?.startsWith("/onboarding") || pathname?.startsWith("/editor")) {
    return null;
  }

  const handleMouseEnter = () => {
    if (dropdownTimeoutRef.current) clearTimeout(dropdownTimeoutRef.current);
    setSolutionsOpen(true);
  };

  const handleMouseLeave = () => {
    dropdownTimeoutRef.current = setTimeout(() => {
      setSolutionsOpen(false);
    }, 150);
  };

  // Clean nav links matching OpusClip reference (no changelog!)
  const navLinks: NavLink[] = [
    { href: "/", label: "Home" },
    { href: "/plans", label: "Pricing" },
    { href: "/blog", label: "Blog" },
    { href: "/about", label: "About" },
  ];

  const isActive = (href: string) => {
    if (href.startsWith("http")) return false;
    return href === "/" ? pathname === "/" : pathname.startsWith(href);
  };

  const handleLogout = async () => {
    closeUserMenu();
    await logout();
  };

  return (
    <>
    {pathname === "/" && <BrandEntry />}
    <header className="sticky top-0 z-50">
      <div className="flex h-16 w-full items-center justify-between max-sm:gap-3 px-4 sm:px-6 lg:grid lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] lg:px-10">
        <div className="flex min-w-0 items-center">
          <Link href={user ? "/dashboard" : "/"} className="flex min-w-0" onClick={closeMenu} aria-label={user ? "RelatiV Studio" : "RelatiV home"}>
            <BrandLogo iconWidth={46} wordmarkClassName="font-display text-base font-bold tracking-tight text-[#141519]" />
          </Link>
        </div>

        {/* Center Desktop Navigation */}
        <nav className="relative hidden items-center gap-0.5 rounded-full border border-[#141519]/12 bg-white/80 p-1 backdrop-blur-xl backdrop-saturate-150 shadow-[inset_0_1px_0_rgba(255,255,255,0.9),0_8px_24px_rgba(20,21,25,0.08)] lg:flex">
          <Link
            href={user ? "/dashboard" : "/"}
            aria-current={pathname === (user ? "/dashboard" : "/") ? "page" : undefined}
            className={navPillClass(pathname === (user ? "/dashboard" : "/"))}
          >
            {user ? "Studio" : "Home"}
          </Link>

          {/* Solutions dropdown */}
          <div
            onMouseEnter={handleMouseEnter}
            onMouseLeave={handleMouseLeave}
          >
            <button
              onClick={() => setSolutionsOpen((v) => !v)}
              className={`${navPillClass(solutionsOpen || SOLUTIONS_LIST.some(({ href }) => isActive(href)))} cursor-pointer`}
              aria-expanded={solutionsOpen}
            >
              <span>Solutions</span>
              <ChevronDown
                className={`w-3.5 h-3.5 transition-transform duration-200 ${
                  solutionsOpen ? "rotate-180 text-current" : "text-current opacity-75"
                }`}
              />
            </button>

            <AnimatePresence>
              {solutionsOpen && (
                <motion.div
                  initial={{ opacity: 0, y: 8, scale: 0.99 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: 6, scale: 0.99 }}
                  transition={{ duration: 0.16, ease: "easeOut" }}
                  className="absolute left-1/2 -translate-x-1/2 top-full mt-2 w-[min(820px,calc(100vw-3rem))] rounded-2xl border border-[#141519]/12 bg-[#FAF8F3]/98 backdrop-blur-2xl p-6 sm:p-7 shadow-[0_20px_50px_rgba(20,21,25,0.14)] z-50 text-left"
                >
                  <div className="grid grid-cols-3 gap-6">
                    {SOLUTIONS_COLUMNS.map((col, colIdx) => (
                      <div key={colIdx} className="space-y-4">
                        {col.map((item) => (
                          <Link
                            key={item.id}
                            href={item.href}
                            onClick={() => setSolutionsOpen(false)}
                            className="group block p-2 rounded-lg hover:bg-[#141519]/[0.05] transition-colors"
                          >
                            <h4 className="text-[14px] font-semibold text-[#141519] group-hover:text-[#2546D8] transition-colors">
                              {item.title}
                            </h4>
                            <p className="text-[12px] text-[#4B5260] leading-snug mt-1 group-hover:text-[#141519] transition-colors">
                              {item.description}
                            </p>
                          </Link>
                        ))}
                      </div>
                    ))}
                  </div>
                  <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-[#141519]/10 pt-4">
                    <span className="text-[11px] text-[#666E7D]">One clipper for every format.</span>
                    <Link
                      href="/use-cases"
                      onClick={() => setSolutionsOpen(false)}
                      className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#2546D8] transition hover:text-[#1D3AC7]"
                    >
                      All use cases
                      <ArrowUpRight size={12} aria-hidden="true" />
                    </Link>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </div>

          <Link
            href="/plans"
            aria-current={isActive("/plans") ? "page" : undefined}
            className={navPillClass(isActive("/plans"))}
          >
            Pricing
          </Link>
          <Link
            href="/blog"
            aria-current={isActive("/blog") ? "page" : undefined}
            className={navPillClass(isActive("/blog"))}
          >
            Blog
          </Link>
          <Link
            href="/about"
            aria-current={isActive("/about") ? "page" : undefined}
            className={navPillClass(isActive("/about"))}
          >
            About
          </Link>
        </nav>

        {/* Right Action Section */}
        <div className="flex shrink-0 items-center justify-end gap-2 sm:gap-3 lg:justify-self-end">
          {!user ? (
            <>
              <Link
                href="/dashboard"
                className="hidden min-[460px]:inline-flex items-center gap-1 px-3.5 py-1.5 rounded-full whitespace-nowrap border border-[#141519]/15 bg-white/80 hover:bg-white text-[#141519] text-xs font-semibold transition shadow-[0_1px_2px_rgba(20,21,25,0.05)]"
              >
                My dashboard
              </Link>
              <Link
                href="/signup"
                className="inline-flex items-center justify-center whitespace-nowrap rounded-full bg-[#141519] px-4 py-2 text-xs font-bold text-[#FAF8F3] shadow-[0_4px_14px_rgba(20,21,25,0.18)] transition hover:bg-[#2546D8]"
              >
                Get started
              </Link>
            </>
          ) : (
            <>
              <Link
                href="/dashboard"
                className="hidden min-[370px]:inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full whitespace-nowrap border border-[#141519]/15 bg-white/80 hover:bg-white text-[#141519] text-xs font-semibold transition"
              >
                Open Studio
              </Link>
              <div className="relative">
                <button
                  onClick={() => setUserMenuOpen((v) => !v)}
                  className="flex items-center gap-2 p-1 rounded-lg border border-[#141519]/12 bg-white/80 hover:bg-white transition"
                  aria-label="User menu"
                  aria-expanded={userMenuOpen}
                >
                  <div className="h-7 w-7 rounded-md bg-[#141519] border border-[#141519]/15 flex items-center justify-center font-bold text-xs text-[#FAF8F3]">
                    {user.name.slice(0, 1).toUpperCase()}
                  </div>
                </button>
                <AnimatePresence>
                  {userMenuOpen && (
                    <>
                      <div
                        className="fixed inset-0 z-30"
                        onClick={closeUserMenu}
                        aria-hidden="true"
                      />
                      <motion.div
                        initial={{ opacity: 0, y: -6, scale: 0.98 }}
                        animate={{ opacity: 1, y: 0, scale: 1 }}
                        exit={{ opacity: 0, y: -6, scale: 0.98 }}
                        className="absolute right-0 mt-2 w-48 rounded-xl border border-[#141519]/12 bg-[#FAF8F3] p-2 shadow-[0_16px_40px_rgba(20,21,25,0.14)] z-40 space-y-1 text-xs"
                      >
                        <div className="px-3 py-2 border-b border-[#141519]/10">
                          <p className="font-semibold text-[#141519] truncate">{user.name}</p>
                          <p className="text-[10px] text-[#666E7D] truncate">{user.email}</p>
                        </div>
                        <Link
                          href="/dashboard"
                          onClick={closeUserMenu}
                          className="block px-3 py-1.5 rounded-lg text-[#4B5260] hover:text-[#141519] hover:bg-[#141519]/[0.05] transition"
                        >
                          Studio Dashboard
                        </Link>
                        <Link
                          href="/account"
                          onClick={closeUserMenu}
                          className="block px-3 py-1.5 rounded-lg text-[#4B5260] hover:text-[#141519] hover:bg-[#141519]/[0.05] transition"
                        >
                          Account Settings
                        </Link>
                        <button
                          onClick={handleLogout}
                          className="w-full text-left px-3 py-1.5 rounded-lg text-rose-400 hover:bg-rose-500/10 transition"
                        >
                          Sign out
                        </button>
                      </motion.div>
                    </>
                  )}
                </AnimatePresence>
              </div>
            </>
          )}

          <ThemeToggle className="lg:max-xl:hidden"/>
          {/* Mobile hamburger */}
          <button
            onClick={() => setMenuOpen(!menuOpen)}
            className="lg:hidden p-2 rounded-lg text-[#4B5260] hover:text-[#141519] hover:bg-[#141519]/[0.06]"
            aria-label="Toggle menu"
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              {menuOpen ? (
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
              ) : (
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 6h16M4 12h16M4 18h16" />
              )}
            </svg>
          </button>
        </div>
      </div>

      {/* Mobile Menu Dropdown */}
      <AnimatePresence>
        {menuOpen && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            className="lg:hidden border-t border-[#141519]/10 bg-[#F6F3EC] px-6 py-4 space-y-3 text-sm"
          >
            <Link
              href="/"
              onClick={closeMenu}
              className="block py-1.5 text-[#4B5260] hover:text-[#141519]"
            >
              Home
            </Link>

            {/* Mobile Solutions Accordion */}
            <div>
              <button
                onClick={() => setMobileSolutionsOpen(!mobileSolutionsOpen)}
                className="flex items-center justify-between w-full py-1.5 text-[#4B5260] hover:text-[#141519] cursor-pointer"
              >
                <span>Solutions</span>
                <ChevronDown
                  className={`w-4 h-4 transition-transform ${
                    mobileSolutionsOpen ? "rotate-180 text-[#141519]" : "text-[#666E7D]"
                  }`}
                />
              </button>

              {mobileSolutionsOpen && (
                <div className="pl-3 mt-2 space-y-2.5 border-l border-[#141519]/12 py-1">
                  {SOLUTIONS_LIST.map((item) => (
                    <Link
                      key={item.id}
                      href={item.href}
                      onClick={closeMenu}
                      className="block py-1"
                    >
                      <p className="text-xs font-semibold text-[#141519]">{item.title}</p>
                      <p className="text-[11px] text-[#666E7D] truncate">{item.description}</p>
                    </Link>
                  ))}
                  <Link
                    href="/use-cases"
                    onClick={closeMenu}
                    className="block pt-2 text-xs font-semibold text-[#2546D8]"
                  >
                    All use cases →
                  </Link>
                </div>
              )}
            </div>

            <Link
              href="/plans"
              onClick={closeMenu}
              className="block py-1.5 text-[#4B5260] hover:text-[#141519]"
            >
              Pricing
            </Link>
            <Link
              href="/blog"
              onClick={closeMenu}
              className="block py-1.5 text-[#4B5260] hover:text-[#141519]"
            >
              Blog
            </Link>
            <Link
              href="/about"
              onClick={closeMenu}
              className="block py-1.5 text-[#4B5260] hover:text-[#141519]"
            >
              About
            </Link>

            <div className="pt-2 border-t border-[#141519]/10">
              <Link
                href="/dashboard"
                onClick={closeMenu}
                className="block py-2 text-[#141519] font-semibold"
              >
                Open Studio Dashboard →
              </Link>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </header>
    </>
  );
}
