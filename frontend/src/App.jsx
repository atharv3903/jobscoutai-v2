import React, { useState, useEffect, useRef } from "react";
import {
  BarChart3,
  TrendingUp,
  Building2,
  MapPin,
  Users,
  Briefcase,
  Target,
  Award,
  Zap,
  Activity,
} from "lucide-react";
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  BarElement,
  LineElement,
  PointElement,
  ArcElement,
  Title,
  Tooltip,
  Legend,
  RadialLinearScale,
} from "chart.js";
import { Bar, Line, Pie, Doughnut, Radar, PolarArea } from "react-chartjs-2";
import { marked } from "marked";

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  LineElement,
  PointElement,
  ArcElement,
  RadialLinearScale,
  Title,
  Tooltip,
  Legend
);

const API_BASE = import.meta.env.VITE_BACKEND_API_URL;

const INSIGHTS = [
  {
    id: "industry",
    name: "Industry Heatmap",
    icon: Building2,
    endpoint: "/insights/industry_heatmap",
  },
  {
    id: "top-companies",
    name: "Top Hiring Companies",
    icon: Award,
    endpoint: "/insights/top_hiring_companies",
  },
  {
    id: "competition",
    name: "Job Competition",
    icon: Target,
    endpoint: "/insights/competition",
  },
  {
    id: "jobs-by-city",
    name: "Jobs by City",
    icon: MapPin,
    endpoint: "/insights/jobs_by_city",
  },
  {
    id: "jobs-by-state",
    name: "Jobs by State",
    icon: MapPin,
    endpoint: "/insights/jobs_by_state",
  },
  {
    id: "seniority",
    name: "Seniority Breakdown",
    icon: Users,
    endpoint: "/insights/seniority_breakdown",
  },
  {
    id: "skills",
    name: "Skills Frequency",
    icon: Zap,
    endpoint: "/insights/skill_frequency",
  },
  {
    id: "worktype",
    name: "Work Type Distribution",
    icon: Briefcase,
    endpoint: "/insights/work_type_distribution",
  },
  {
    id: "prestige",
    name: "Prestigious Companies",
    icon: Award,
    endpoint: "/insights/prestigious_companies",
  },
  {
    id: "flex-index",
    name: "Best Flex-Index Roles",
    icon: Activity,
    endpoint: "/insights/flex_index_top_roles",
  },
  {
    id: "role-growth",
    name: "Fastest-Growing Roles",
    icon: TrendingUp,
    endpoint: "/insights/fastest_growing_roles",
  },
  {
    id: "industry-seniority",
    name: "Industry × Seniority",
    icon: BarChart3,
    endpoint: "/insights/industry_seniority_matrix",
  },
  {
    id: "best-cities-by-role",
    name: "Best Cities by Role",
    icon: MapPin,
    endpoint: "/insights/best_cities_for_roles",
  },
  {
    id: "company-size-per-role",
    name: "Avg Company Size",
    icon: Building2,
    endpoint: "/insights/avg_company_size_per_role",
  },
  {
    id: "industry-worktype",
    name: "Industry Work-Type",
    icon: Briefcase,
    endpoint: "/insights/industry_worktype_preference",
  },
  {
    id: "industry-competition",
    name: "Industry Competition",
    icon: Target,
    endpoint: "/insights/industry_competitiveness_score",
  },
  {
    id: "city-density",
    name: "City Hiring Density",
    icon: MapPin,
    endpoint: "/insights/city_hiring_density",
  },
  {
    id: "role-popularity",
    name: "Role Popularity",
    icon: TrendingUp,
    endpoint: "/insights/role_popularity",
  },
];

const CHART_TYPES = [
  { id: "bar", name: "Bar Chart", component: Bar },
  { id: "line", name: "Line Chart", component: Line },
  { id: "pie", name: "Pie Chart", component: Pie },
  { id: "doughnut", name: "Doughnut Chart", component: Doughnut },
  { id: "radar", name: "Radar Chart", component: Radar },
  { id: "polar", name: "Polar Area", component: PolarArea },
];

const COLORS = [
  "rgba(99, 102, 241, 0.8)",
  "rgba(168, 85, 247, 0.8)",
  "rgba(236, 72, 153, 0.8)",
  "rgba(251, 146, 60, 0.8)",
  "rgba(34, 197, 94, 0.8)",
  "rgba(14, 165, 233, 0.8)",
  "rgba(248, 113, 113, 0.8)",
  "rgba(250, 204, 21, 0.8)",
  "rgba(163, 230, 53, 0.8)",
  "rgba(192, 132, 252, 0.8)",
];

export default function JobScoutAI() {
  const [selectedInsight, setSelectedInsight] = useState(INSIGHTS[0]);
  const [chartType, setChartType] = useState("bar");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [stats, setStats] = useState({ companies: 0, jobs: 0, cities: 0 });
  const [open, setOpen] = useState(false);
  const [Prompt,setPrompt] = useState("");
  const [Response,setResponse] = useState("");
  const [Generating,setGenerating] = useState(false);
  const GeneratingRef = useRef(false);

  const timeouts = useRef([]);
  
  useEffect(() => {
    fetchStats();
  }, []);

  useEffect(() => {
    if (selectedInsight) {
      fetchInsightData();
    }
  }, [selectedInsight]);

  useEffect(() => {
    GeneratingRef.current = Generating;
  }, [Generating]);

  const fetchStats = async () => {
    try {
      const [companiesRes, jobsRes] = await Promise.all([
        fetch(`${API_BASE}/companies?limit=1`),
        fetch(`${API_BASE}/jobs?limit=1`),
      ]);
      const citiesRes = await fetch(`${API_BASE}/insights/jobs_by_city`);
      const citiesData = citiesRes.ok ? await citiesRes.json() : { data: {} };
      const companiesData = await companiesRes.json();
      const jobsData = await jobsRes.json();


      setStats({
        companies: companiesData.total || 0,
        jobs: jobsData.total || 0,
        cities: Object.keys(citiesData.data || {}).length,
      });
    } catch (err) {
      console.error("Failed to fetch stats:", err);
    }
  };

  const fetchInsightData = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}${selectedInsight.endpoint}`);
      const jsonData = await res.json();
      if (!res.ok) throw new Error(jsonData.error || res.statusText);
      setData(jsonData.data);
    } catch (err) {
      setError(
        `Failed to load data: ${err.message}. Is the backend running at ${API_BASE}?`
      );
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  const prepareChartData = () => {
    if (!data) return null;

    let labels = [];
    let values = [];

    const firstNumber = (o) =>
      typeof o === "number" ? o : Object.values(o || {}).find((v) => typeof v === "number") ?? 0;
    const total = (o) =>
      typeof o === "number" ? o : Object.values(o || {}).reduce((a, v) => a + (typeof v === "number" ? v : 0), 0);
    if (Array.isArray(data)) {
      labels = data.map((item) => item.company ?? Object.values(item)[0]);
      values = data.map((item) => item.prestige ?? firstNumber(item));
    } else if (typeof data === "object") {
      const entries = Object.entries(data).filter(([, v]) => v !== null && typeof v !== "string");
      const nested = entries.some(([, v]) => typeof v === "object" && !Array.isArray(v));
      const isMatrix = nested && entries.every(([, v]) => Object.values(v).every((x) => typeof x === "number"));
      labels = entries.map(([k]) => k);
      values = entries.map(([, v]) => (isMatrix ? total(v) : firstNumber(v)));
    }

    // Limit to top 15 for better visualization
    if (labels.length > 15) {
      labels = labels.slice(0, 15);
      values = values.slice(0, 15);
    }

    return {
      labels,
      datasets: [
        {
          label: selectedInsight.name,
          data: values,
          backgroundColor: COLORS,
          borderColor: COLORS.map((c) => c.replace("0.8", "1")),
          borderWidth: 2,
          tension: 0.4,
        },
      ],
    };
  };

  const onPromptChange = (e) => {
      setPrompt(e.target.value)
    };

    const handlePrompt = async() => {
    setResponse("");
    setGenerating(true);
    fetch(`${API_BASE}/ai/query`,{
      method: 'Post',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        question: Prompt,
        insight: selectedInsight.endpoint.split("/").pop()
      })
    })
    .then(res => res.json())
    .then(data => {
      if (!GeneratingRef.current) {
        return;
      }
      timeouts.current.forEach(clearTimeout);
      timeouts.current = [];
      const fullText = marked(data.answer || (data.error ? `**Error:** ${data.error}` : "Please enter a question."));
      for (let i = 0; i < fullText.length; i++) {
        const timeout = setTimeout(() => {
          setResponse(prev => prev + fullText.charAt(i));
        }, i * 10);
        timeouts.current.push(timeout);
      }
      const finalTimeout = setTimeout(() => {
        setGenerating(false);
      }, fullText.length * 10);
      timeouts.current.push(finalTimeout);
    });
  }
  const chartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: {
        display: ["pie", "doughnut", "polar"].includes(chartType),
        position: "right",
        labels: {
          color: "#e5e7eb",
          font: { size: 11 },
          padding: 10,
          usePointStyle: true,
        },
      },
      tooltip: {
        backgroundColor: "rgba(17, 24, 39, 0.95)",
        titleColor: "#f3f4f6",
        bodyColor: "#e5e7eb",
        borderColor: "#374151",
        borderWidth: 1,
        padding: 12,
        displayColors: true,
      },
    },
    scales: !["pie", "doughnut", "radar", "polar"].includes(chartType)
      ? {
          x: {
            ticks: { color: "#9ca3af", font: { size: 11 } },
            grid: { color: "rgba(75, 85, 99, 0.2)" },
          },
          y: {
            ticks: { color: "#9ca3af", font: { size: 11 } },
            grid: { color: "rgba(75, 85, 99, 0.2)" },
          },
        }
      : undefined,
  };

  const ChartComponent =
    CHART_TYPES.find((t) => t.id === chartType)?.component || Bar;
  const chartData = prepareChartData();

  return (
    <div className="min-h-screen bg-gradient-to-br from-gray-900 via-gray-800 to-gray-900 text-gray-100">
      {open && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm"
          onClick={() => setOpen(false)}
        >
          <div
            className="bg-gray-900 w-[95%] max-w-3xl rounded-2xl shadow-2xl border border-gray-700 p-6 relative animate-fadeIn"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              onClick={() => setOpen(false)}
              className="absolute top-3 right-3 text-gray-400 hover:text-white"
            >
              ✕
            </button>

            <h2 className="text-xl font-semibold mb-4 text-gray-100 text-center">
              AI Assistant
            </h2>

            <textarea
              value={Prompt}
              onChange={onPromptChange}
              placeholder="Ask anything related to job insights..."
              className="w-full h-32 resize-none border border-gray-700 bg-gray-800 rounded-lg px-3 py-2 text-sm text-gray-200 focus:outline-none focus:ring-2 focus:ring-indigo-500"
            />

            {Response && <div
              className="mt-4 text-sm text-gray-300 max-h-48 overflow-y-auto border border-gray-700 rounded-lg p-3 bg-gray-800"
              dangerouslySetInnerHTML={{ __html: Response }}
            />}

            {Generating ? (
              <button
                type="button"
                className="mt-4 w-full bg-red-600 text-white py-2 rounded-lg font-medium hover:bg-red-700 transition"
                onClick={() => {
                  timeouts.current.forEach(clearTimeout);
                  timeouts.current = [];
                  setGenerating(false);
                }}
              >
                Stop Generating
              </button>
            ) : (
              <button
                type="button"
                className="mt-4 w-full bg-indigo-600 text-white py-2 rounded-lg font-medium hover:bg-indigo-700 transition"
                onClick={handlePrompt}
              >
                Ask
              </button>
            )}
          </div>
        </div>
      )}


      <header className="bg-gray-800/50 backdrop-blur-xl border-b border-gray-700/50 sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-6 py-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="bg-gradient-to-br from-indigo-500 to-purple-600 p-2 rounded-lg">
                <BarChart3 className="w-7 h-7 text-white" />
              </div>
              <div>
                <h1 className="text-2xl font-bold bg-gradient-to-r from-indigo-400 to-purple-500 bg-clip-text text-transparent">
                  JobScoutAI
                </h1>
                <p className="text-xs text-gray-400">
                  LinkedIn Job Market Analytics
                </p>
              </div>
            </div>
            <div className="flex gap-4">
              <div className="bg-gray-700/50 px-4 py-2 rounded-lg border border-gray-600/50">
                <div className="text-xs text-gray-400">Companies</div>
                <div className="text-lg font-bold text-indigo-400">
                  {stats.companies.toLocaleString()}
                </div>
              </div>
              <div className="bg-gray-700/50 px-4 py-2 rounded-lg border border-gray-600/50">
                <div className="text-xs text-gray-400">Jobs</div>
                <div className="text-lg font-bold text-purple-400">
                  {stats.jobs.toLocaleString()}
                </div>
              </div>
              <div className="bg-gray-700/50 px-4 py-2 rounded-lg border border-gray-600/50">
                <div className="text-xs text-gray-400">Cities</div>
                <div className="text-lg font-bold text-pink-400">
                  {stats.cities.toLocaleString()}
                </div>
              </div>
            </div>
          </div>
        </div>
      </header>

      <div className="flex max-w-7xl mx-auto p-6 gap-6">
        <aside className="w-64 flex-shrink-0">
          <div className="bg-gray-800/50 backdrop-blur-xl rounded-xl border border-gray-700/50 p-4 sticky top-24">
            <div className="flex items-center justify-around py-3">
            <h2 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-0">
              Analytics
            </h2>

            <button
              onClick={() => setOpen(true)}
              className="px-4 py-2 rounded-lg text-sm font-medium transition-all bg-gradient-to-r from-indigo-600 to-purple-600 text-white shadow-lg shadow-indigo-500/30"
            >
              ASK AI
            </button>
          </div>
          

            <div className="space-y-1 max-h-[calc(100vh-200px)] overflow-y-auto pr-2 custom-scrollbar">
              {INSIGHTS.map((insight) => {
                const Icon = insight.icon;
                return (
                  <button
                    key={insight.id}
                    onClick={() => setSelectedInsight(insight)}
                    className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg transition-all ${
                      selectedInsight.id === insight.id
                        ? "bg-gradient-to-r from-indigo-600 to-purple-600 text-white shadow-lg shadow-indigo-500/30"
                        : "text-gray-300 hover:bg-gray-700/50 hover:text-white"
                    }`}
                  >
                    <Icon className="w-4 h-4 flex-shrink-0" />
                    <span className="text-sm font-medium truncate">
                      {insight.name}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        </aside>

        <main className="flex-1 min-w-0">
          <div className="bg-gray-800/50 backdrop-blur-xl rounded-xl border border-gray-700/50 p-6">
            <div className="flex items-center justify-between mb-6 pb-4 border-b border-gray-700/50">
              <div>
                <h2 className="text-2xl font-bold text-gray-100">
                  {selectedInsight.name}
                </h2>
                <p className="text-sm text-gray-400 mt-1">
                  Visual representation of job market data
                </p>
              </div>
              <div className="flex gap-2 flex-wrap">
                {CHART_TYPES.map((type) => (
                  <button
                    key={type.id}
                    onClick={() => setChartType(type.id)}
                    className={`px-4 py-2 rounded-lg text-sm font-medium transition-all ${
                      chartType === type.id
                        ? "bg-gradient-to-r from-indigo-600 to-purple-600 text-white shadow-lg"
                        : "bg-gray-700/50 text-gray-300 hover:bg-gray-700 hover:text-white"
                    }`}
                  >
                    {type.name}
                  </button>
                ))}
              </div>
            </div>

            <div
              className="bg-gray-900/50 rounded-xl p-6 border border-gray-700/30"
              style={{ height: "600px" }}
            >
              {loading && (
                <div className="h-full flex items-center justify-center">
                  <div className="text-center">
                    <div className="animate-spin rounded-full h-16 w-16 border-b-2 border-indigo-500 mx-auto mb-4"></div>
                    <p className="text-gray-400">Loading insights...</p>
                  </div>
                </div>
              )}

              {error && (
                <div className="h-full flex items-center justify-center">
                  <div className="bg-red-900/20 border border-red-500/30 rounded-lg p-6 max-w-md">
                    <p className="text-red-400 text-center">{error}</p>
                  </div>
                </div>
              )}

              {!loading && !error && chartData && (
                <div className="h-full">
                  <ChartComponent data={chartData} options={chartOptions} />
                </div>
              )}

              {!loading && !error && !chartData && (
                <div className="h-full flex items-center justify-center">
                  <p className="text-gray-500">No data available</p>
                </div>
              )}
            </div>
          </div>
        </main>
      </div>

      <style>{`
        .custom-scrollbar::-webkit-scrollbar {
          width: 6px;
        }
        .custom-scrollbar::-webkit-scrollbar-track {
          background: rgba(55, 65, 81, 0.3);
          border-radius: 3px;
        }
        .custom-scrollbar::-webkit-scrollbar-thumb {
          background: rgba(99, 102, 241, 0.5);
          border-radius: 3px;
        }
        .custom-scrollbar::-webkit-scrollbar-thumb:hover {
          background: rgba(99, 102, 241, 0.7);
        }
        @keyframes fadeIn {
          from { opacity: 0; transform: scale(0.95); }
          to { opacity: 1; transform: scale(1); }
        }
        .animate-fadeIn {
          animation: fadeIn .15s ease-out;
        }
      `}</style>
    </div>
  );
}
