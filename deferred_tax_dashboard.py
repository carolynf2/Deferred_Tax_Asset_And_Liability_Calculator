import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime, timedelta
import json
from deferred_tax_database import DeferredTaxDatabase
from deferred_tax_calculator import DeferredTaxCalculator
from deferred_tax_analyzer import DeferredTaxAnalyzer
from deferred_tax_reporter import DeferredTaxReporter

class DeferredTaxDashboard:
    def __init__(self):
        self.db = DeferredTaxDatabase()
        self.calculator = DeferredTaxCalculator()
        self.analyzer = DeferredTaxAnalyzer()
        self.reporter = DeferredTaxReporter()
        
    def run(self):
        st.set_page_config(
            page_title="Deferred Tax Asset/Liability Calculator",
            page_icon="📊",
            layout="wide",
            initial_sidebar_state="expanded"
        )
        
        st.title("📊 Deferred Tax Asset/Liability Calculator")
        st.markdown("---")
        
        # Sidebar navigation
        with st.sidebar:
            st.header("Navigation")
            page = st.selectbox(
                "Select Page",
                ["Overview", "Tax Calculations", "Difference Analysis", "Reporting", "Provision Analysis", "Planning Tools"]
            )
            
            st.markdown("---")
            st.header("Company & Period Selection")
            
            # Get available companies and periods
            companies = self._get_companies()
            if companies:
                company_options = {f"{c['company_name']} ({c['company_code']})": c['id'] for c in companies}
                selected_company_name = st.selectbox("Select Company", list(company_options.keys()))
                selected_company_id = company_options[selected_company_name]
                
                periods = self._get_periods(selected_company_id)
                if periods:
                    period_options = {f"{p['period_name']} ({p['period_id']})": p['period_id'] for p in periods}
                    selected_period_name = st.selectbox("Select Period", list(period_options.keys()))
                    selected_period_id = period_options[selected_period_name]
                else:
                    st.error("No periods found for selected company")
                    selected_period_id = None
            else:
                st.error("No companies found in database")
                selected_company_id = None
                selected_period_id = None
        
        # Main content based on selected page
        if selected_company_id and selected_period_id:
            if page == "Overview":
                self.show_overview_page(selected_company_id, selected_period_id)
            elif page == "Tax Calculations":
                self.show_calculations_page(selected_company_id, selected_period_id)
            elif page == "Difference Analysis":
                self.show_analysis_page(selected_company_id, selected_period_id)
            elif page == "Reporting":
                self.show_reporting_page(selected_company_id, selected_period_id)
            elif page == "Provision Analysis":
                self.show_provision_page(selected_company_id, selected_period_id)
            elif page == "Planning Tools":
                self.show_planning_page(selected_company_id, selected_period_id)
        else:
            st.error("Please ensure companies and periods are set up in the database")
    
    def _get_companies(self):
        """Get list of companies from database"""
        try:
            conn = self.db.get_connection()
            query = "SELECT id, company_code, company_name FROM companies ORDER BY company_name"
            companies_df = pd.read_sql_query(query, conn)
            conn.close()
            return companies_df.to_dict('records')
        except:
            return []
    
    def _get_periods(self, company_id):
        """Get list of periods for a company"""
        try:
            conn = self.db.get_connection()
            query = """
                SELECT period_id, period_name, fiscal_year, quarter 
                FROM financial_periods 
                WHERE company_id = ? 
                ORDER BY fiscal_year DESC, quarter DESC
            """
            periods_df = pd.read_sql_query(query, conn, params=[company_id])
            conn.close()
            return periods_df.to_dict('records')
        except:
            return []
    
    def show_overview_page(self, company_id, period_id):
        st.header("🏢 Deferred Tax Overview")
        
        try:
            # Calculate deferred taxes
            with st.spinner("Calculating deferred tax positions..."):
                deferred_calc = self.calculator.calculate_deferred_taxes(company_id, period_id)
            
            # Display key metrics
            col1, col2, col3, col4 = st.columns(4)
            
            with col1:
                st.metric("Total DTA", f"${deferred_calc['total_dta']:,.2f}")
            
            with col2:
                st.metric("Total DTL", f"${deferred_calc['total_dtl']:,.2f}")
            
            with col3:
                net_position = deferred_calc['net_position']
                net_label = "Net DTA" if net_position >= 0 else "Net DTL"
                st.metric(net_label, f"${abs(net_position):,.2f}")
            
            with col4:
                st.metric("Tax Rate", f"{deferred_calc['base_tax_rate']:.1%}")
            
            # Visualizations
            st.subheader("📈 Position Analysis")
            
            col1, col2 = st.columns(2)
            
            with col1:
                # DTA vs DTL comparison
                fig1 = go.Figure(data=[
                    go.Bar(name='DTA', x=['Assets'], y=[deferred_calc['total_dta']], marker_color='lightgreen'),
                    go.Bar(name='DTL', x=['Liabilities'], y=[deferred_calc['total_dtl']], marker_color='lightcoral')
                ])
                fig1.update_layout(
                    title="Deferred Tax Assets vs Liabilities",
                    yaxis_title="Amount ($)",
                    barmode='group',
                    height=400
                )
                st.plotly_chart(fig1, use_container_width=True)
            
            with col2:
                # Breakdown by difference type
                if deferred_calc['calculations']:
                    calc_df = pd.DataFrame(deferred_calc['calculations'])
                    type_summary = calc_df.groupby('difference_type').agg({
                        'dta_amount': 'sum',
                        'dtl_amount': 'sum'
                    }).reset_index()
                    type_summary['net_amount'] = type_summary['dta_amount'] - type_summary['dtl_amount']
                    type_summary['abs_amount'] = abs(type_summary['net_amount'])
                    
                    fig2 = px.pie(
                        type_summary,
                        values='abs_amount',
                        names='difference_type',
                        title="Positions by Difference Type"
                    )
                    fig2.update_layout(height=400)
                    st.plotly_chart(fig2, use_container_width=True)
            
            # Detailed breakdown
            st.subheader("📋 Detailed Calculations")
            if deferred_calc['calculations']:
                calc_df = pd.DataFrame(deferred_calc['calculations'])
                
                # Format for display
                display_df = calc_df[[
                    'account_code', 'account_name', 'difference_type', 'difference_amount',
                    'dta_amount', 'dtl_amount', 'valuation_allowance_amount', 'tax_rate_used'
                ]].copy()
                
                display_df['difference_amount'] = display_df['difference_amount'].apply(lambda x: f"${x:,.2f}")
                display_df['dta_amount'] = display_df['dta_amount'].apply(lambda x: f"${x:,.2f}")
                display_df['dtl_amount'] = display_df['dtl_amount'].apply(lambda x: f"${x:,.2f}")
                display_df['valuation_allowance_amount'] = display_df['valuation_allowance_amount'].apply(lambda x: f"${x:,.2f}")
                display_df['tax_rate_used'] = display_df['tax_rate_used'].apply(lambda x: f"{x:.1%}")
                
                st.dataframe(display_df, use_container_width=True, hide_index=True)
            else:
                st.info("No deferred tax calculations available for this period")
            
            # Analysis summary
            if 'analysis' in deferred_calc:
                st.subheader("🔍 Analysis Summary")
                analysis = deferred_calc['analysis']
                
                col1, col2, col3 = st.columns(3)
                
                with col1:
                    st.write("**Temporary vs Permanent**")
                    st.write(f"Temporary Differences: {analysis['total_temporary_differences']}")
                    st.write(f"Permanent Differences: {analysis['total_permanent_differences']}")
                
                with col2:
                    st.write("**Risk Assessment**")
                    risk_data = analysis.get('risk_assessment', {})
                    st.write(f"Valuation Allowance: ${risk_data.get('total_valuation_allowance_needed', 0):,.2f}")
                    st.write(f"Realization Likelihood: {risk_data.get('realization_likelihood', 'N/A')}")
                
                with col3:
                    st.write("**Reversal Analysis**")
                    reversal_data = analysis.get('reversal_analysis', {})
                    st.write(f"Reversals with Dates: {reversal_data.get('differences_with_reversal_dates', 0)}")
                    st.write(f"Avg Reversal Period: {reversal_data.get('average_reversal_period_years', 0)} years")
        
        except Exception as e:
            st.error(f"Error loading overview: {str(e)}")
    
    def show_calculations_page(self, company_id, period_id):
        st.header("🧮 Tax Calculations")
        
        # Tax provision calculator
        st.subheader("Tax Provision Calculator")
        
        col1, col2 = st.columns(2)
        
        with col1:
            pretax_income = st.number_input(
                "Pre-tax Book Income ($)",
                value=1000000.0,
                step=10000.0,
                format="%.2f"
            )
        
        with col2:
            jurisdiction = st.selectbox(
                "Tax Jurisdiction",
                ["US-FEDERAL", "US-CA", "US-NY", "CAN-FEDERAL"]
            )
        
        if st.button("Calculate Tax Provision", type="primary"):
            try:
                with st.spinner("Calculating tax provision..."):
                    provision_calc = self.calculator.calculate_tax_provision(
                        company_id, period_id, pretax_income, jurisdiction
                    )
                
                # Display results
                st.success("Tax provision calculated successfully!")
                
                col1, col2, col3 = st.columns(3)
                
                with col1:
                    st.metric("Current Tax Expense", f"${provision_calc['current_tax_expense']:,.2f}")
                    st.metric("Taxable Income", f"${provision_calc['taxable_income']:,.2f}")
                
                with col2:
                    st.metric("Deferred Tax Expense/Benefit", f"${provision_calc['deferred_tax_expense_benefit']:,.2f}")
                    st.metric("Effective Tax Rate", f"{provision_calc['effective_tax_rate']:.2f}%")
                
                with col3:
                    st.metric("Total Tax Provision", f"${provision_calc['total_tax_provision']:,.2f}")
                    st.metric("Statutory Tax Rate", f"{provision_calc['statutory_tax_rate']:.2f}%")
                
                # Provision components chart
                fig = go.Figure(data=[
                    go.Bar(
                        name='Tax Components',
                        x=['Current Tax', 'Deferred Tax', 'Total Provision'],
                        y=[
                            provision_calc['current_tax_expense'],
                            provision_calc['deferred_tax_expense_benefit'],
                            provision_calc['total_tax_provision']
                        ],
                        marker_color=['lightblue', 'lightgreen', 'navy']
                    )
                ])
                fig.update_layout(
                    title="Tax Provision Components",
                    yaxis_title="Amount ($)",
                    height=400
                )
                st.plotly_chart(fig, use_container_width=True)
                
                # Detailed breakdown
                st.subheader("Calculation Details")
                
                details_data = {
                    'Component': [
                        'Pre-tax Book Income',
                        'Permanent Differences',
                        'Temporary Differences', 
                        'Taxable Income',
                        'Current Tax @ Statutory Rate',
                        'Deferred Tax Expense/Benefit',
                        'Total Tax Provision'
                    ],
                    'Amount': [
                        f"${provision_calc['pretax_book_income']:,.2f}",
                        f"${provision_calc['permanent_differences']:,.2f}",
                        f"${provision_calc['temporary_differences']:,.2f}",
                        f"${provision_calc['taxable_income']:,.2f}",
                        f"${provision_calc['current_tax_expense']:,.2f}",
                        f"${provision_calc['deferred_tax_expense_benefit']:,.2f}",
                        f"${provision_calc['total_tax_provision']:,.2f}"
                    ]
                }
                
                st.table(pd.DataFrame(details_data))
                
            except Exception as e:
                st.error(f"Error calculating tax provision: {str(e)}")
        
        # Reversal schedule generator
        st.subheader("Reversal Schedule Analysis")
        
        if st.button("Generate Reversal Schedule"):
            try:
                with st.spinner("Generating reversal schedule..."):
                    reversal_schedule = self.calculator.generate_reversal_schedule(company_id)
                
                if not reversal_schedule.empty:
                    st.success("Reversal schedule generated!")
                    
                    # Summary by year
                    yearly_summary = reversal_schedule.groupby('reversal_year').agg({
                        'reversal_amount': 'sum',
                        'difference_id': 'count'
                    }).reset_index()
                    yearly_summary.columns = ['Year', 'Total Reversal Amount', 'Number of Differences']
                    
                    # Chart
                    fig = px.bar(
                        yearly_summary,
                        x='Year',
                        y='Total Reversal Amount',
                        title="Projected Reversal Schedule by Year",
                        labels={'Total Reversal Amount': 'Reversal Amount ($)'}
                    )
                    st.plotly_chart(fig, use_container_width=True)
                    
                    # Detailed schedule
                    st.subheader("Detailed Reversal Schedule")
                    
                    # Format for display
                    display_schedule = reversal_schedule.copy()
                    display_schedule['reversal_amount'] = display_schedule['reversal_amount'].apply(lambda x: f"${x:,.2f}")
                    display_schedule['cumulative_reversal'] = display_schedule['cumulative_reversal'].apply(lambda x: f"${x:,.2f}")
                    display_schedule['remaining_balance'] = display_schedule['remaining_balance'].apply(lambda x: f"${x:,.2f}")
                    
                    st.dataframe(display_schedule, use_container_width=True, hide_index=True)
                    
                else:
                    st.info("No reversal schedule data available")
                    
            except Exception as e:
                st.error(f"Error generating reversal schedule: {str(e)}")
    
    def show_analysis_page(self, company_id, period_id):
        st.header("🔍 Difference Analysis")
        
        # Book-tax difference identifier
        st.subheader("Book-Tax Difference Identifier")
        
        st.write("Enter book and tax amounts for different accounts:")
        
        # Account data input
        num_accounts = st.number_input("Number of accounts to analyze", min_value=1, max_value=20, value=3)
        
        account_data = {}
        
        for i in range(num_accounts):
            st.write(f"**Account {i+1}:**")
            col1, col2, col3 = st.columns(3)
            
            with col1:
                account_code = st.text_input(f"Account Code {i+1}", value=f"ACC{i+1:03d}", key=f"acc_code_{i}")
            
            with col2:
                book_amount = st.number_input(f"Book Amount {i+1}", value=0.0, key=f"book_{i}")
            
            with col3:
                tax_amount = st.number_input(f"Tax Amount {i+1}", value=0.0, key=f"tax_{i}")
            
            if account_code and (book_amount != 0 or tax_amount != 0):
                account_data[account_code] = {'book': book_amount, 'tax': tax_amount}
        
        if st.button("Analyze Differences", type="primary") and account_data:
            try:
                with st.spinner("Analyzing book-tax differences..."):
                    differences = self.analyzer.identify_book_tax_differences(
                        company_id, period_id, account_data
                    )
                
                if differences:
                    st.success(f"Identified {len(differences)} differences!")
                    
                    # Summary metrics
                    col1, col2, col3, col4 = st.columns(4)
                    
                    with col1:
                        temporary_count = sum(1 for d in differences if d['is_temporary'])
                        st.metric("Temporary Differences", temporary_count)
                    
                    with col2:
                        permanent_count = sum(1 for d in differences if d['is_permanent'])
                        st.metric("Permanent Differences", permanent_count)
                    
                    with col3:
                        total_difference = sum(d['difference_amount'] for d in differences)
                        st.metric("Total Difference", f"${total_difference:,.2f}")
                    
                    with col4:
                        avg_reversal = sum(d['estimated_reversal_years'] for d in differences if d['is_temporary']) / max(temporary_count, 1)
                        st.metric("Avg Reversal Years", f"{avg_reversal:.1f}")
                    
                    # Detailed results
                    st.subheader("Detailed Analysis Results")
                    
                    results_df = pd.DataFrame(differences)
                    
                    # Format for display
                    display_cols = [
                        'account_code', 'account_name', 'difference_type', 'difference_category',
                        'book_amount', 'tax_amount', 'difference_amount', 'estimated_reversal_years'
                    ]
                    
                    display_df = results_df[display_cols].copy()
                    display_df['book_amount'] = display_df['book_amount'].apply(lambda x: f"${x:,.2f}")
                    display_df['tax_amount'] = display_df['tax_amount'].apply(lambda x: f"${x:,.2f}")
                    display_df['difference_amount'] = display_df['difference_amount'].apply(lambda x: f"${x:,.2f}")
                    
                    st.dataframe(display_df, use_container_width=True, hide_index=True)
                    
                    # Visualization
                    if len(differences) > 1:
                        # Difference type breakdown
                        type_summary = results_df.groupby('difference_type')['difference_amount'].sum().reset_index()
                        
                        fig = px.bar(
                            type_summary,
                            x='difference_type',
                            y='difference_amount',
                            title="Differences by Type",
                            labels={'difference_amount': 'Difference Amount ($)'}
                        )
                        fig.update_xaxes(tickangle=45)
                        st.plotly_chart(fig, use_container_width=True)
                
                else:
                    st.info("No significant differences identified")
                    
            except Exception as e:
                st.error(f"Error analyzing differences: {str(e)}")
        
        # Valuation allowance analysis
        st.subheader("Valuation Allowance Analysis")
        
        if st.button("Perform Valuation Allowance Analysis"):
            try:
                with st.spinner("Analyzing valuation allowance requirements..."):
                    va_analysis = self.analyzer.perform_valuation_allowance_analysis(company_id, period_id)
                
                if 'error' not in va_analysis:
                    st.success("Valuation allowance analysis completed!")
                    
                    # Summary metrics
                    summary = va_analysis['summary_recommendation']
                    
                    col1, col2, col3 = st.columns(3)
                    
                    with col1:
                        st.metric("Total DTA Analyzed", f"${va_analysis['total_dta_amount']:,.2f}")
                    
                    with col2:
                        st.metric("Recommended Allowance", f"${summary['total_valuation_allowance_recommended']:,.2f}")
                    
                    with col3:
                        st.metric("Allowance %", f"{summary['allowance_percentage']:.1f}%")
                    
                    # Overall assessment
                    st.info(f"**Overall Assessment:** {summary['overall_assessment']}")
                    
                    # Individual analyses
                    st.subheader("Individual DTA Analysis")
                    
                    if va_analysis['individual_analyses']:
                        individual_df = pd.DataFrame(va_analysis['individual_analyses'])
                        
                        # Format for display
                        display_individual = individual_df[[
                            'account_code', 'account_name', 'difference_type', 'dta_amount',
                            'final_realization_likelihood', 'recommended_allowance_amount'
                        ]].copy()
                        
                        display_individual['dta_amount'] = display_individual['dta_amount'].apply(lambda x: f"${x:,.2f}")
                        display_individual['final_realization_likelihood'] = display_individual['final_realization_likelihood'].apply(lambda x: f"{x:.1f}%")
                        display_individual['recommended_allowance_amount'] = display_individual['recommended_allowance_amount'].apply(lambda x: f"${x:,.2f}")
                        
                        st.dataframe(display_individual, use_container_width=True, hide_index=True)
                
                else:
                    st.error(va_analysis['error'])
                    
            except Exception as e:
                st.error(f"Error in valuation allowance analysis: {str(e)}")
    
    def show_reporting_page(self, company_id, period_id):
        st.header("📋 Reporting")
        
        # Report type selection
        report_type = st.selectbox(
            "Select Report Type",
            ["Deferred Tax Summary", "Tax Provision Report", "Trend Analysis"]
        )
        
        if report_type == "Deferred Tax Summary":
            if st.button("Generate Summary Report", type="primary"):
                try:
                    with st.spinner("Generating deferred tax summary report..."):
                        report = self.reporter.generate_deferred_tax_summary_report(company_id, period_id)
                    
                    st.success("Report generated successfully!")
                    
                    # Display report sections
                    self._display_summary_report(report)
                    
                except Exception as e:
                    st.error(f"Error generating report: {str(e)}")
        
        elif report_type == "Tax Provision Report":
            if st.button("Generate Provision Report", type="primary"):
                try:
                    with st.spinner("Generating tax provision report..."):
                        report = self.reporter.generate_tax_provision_report(company_id, period_id)
                    
                    if 'error' not in report:
                        st.success("Report generated successfully!")
                        self._display_provision_report(report)
                    else:
                        st.error(report['error'])
                    
                except Exception as e:
                    st.error(f"Error generating report: {str(e)}")
        
        elif report_type == "Trend Analysis":
            st.subheader("Multi-Period Trend Analysis")
            
            # Period selection for trend analysis
            available_periods = self._get_periods(company_id)
            if available_periods:
                selected_periods = st.multiselect(
                    "Select periods for trend analysis",
                    [p['period_id'] for p in available_periods],
                    default=[p['period_id'] for p in available_periods[:4]]
                )
                
                if len(selected_periods) >= 2 and st.button("Generate Trend Analysis"):
                    try:
                        with st.spinner("Analyzing trends across periods..."):
                            trend_analysis = self.analyzer.analyze_deferred_tax_trends(company_id, selected_periods)
                        
                        if 'error' not in trend_analysis:
                            st.success("Trend analysis completed!")
                            self._display_trend_analysis(trend_analysis)
                        else:
                            st.error(trend_analysis['error'])
                        
                    except Exception as e:
                        st.error(f"Error in trend analysis: {str(e)}")
                
                elif len(selected_periods) < 2:
                    st.warning("Please select at least 2 periods for trend analysis")
            else:
                st.error("No periods available for trend analysis")
    
    def _display_summary_report(self, report):
        """Display deferred tax summary report"""
        
        # Report header
        st.subheader(f"Deferred Tax Summary - {report['report_info']['company_name']}")
        st.write(f"Period: {report['report_info']['period_id']} | Generated: {report['report_info']['report_date']}")
        
        # Key metrics
        metrics = report['summary_metrics']
        
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("Total DTA", f"${metrics['total_dta']:,.2f}")
        with col2:
            st.metric("Total DTL", f"${metrics['total_dtl']:,.2f}")
        with col3:
            st.metric("Net Position", f"${metrics['net_position']:,.2f}")
        with col4:
            st.metric("Valuation Allowance", f"${metrics['total_valuation_allowance']:,.2f}")
        
        # Visualizations (if available)
        if 'visualizations' in report:
            st.subheader("📊 Visualizations")
            for viz_name, viz_html in report['visualizations'].items():
                st.components.v1.html(viz_html, height=500)
        
        # Recommendations
        if 'recommendations' in report and report['recommendations']:
            st.subheader("💡 Management Recommendations")
            for rec in report['recommendations']:
                with st.expander(f"{rec['category']} - {rec['priority']} Priority"):
                    st.write(f"**Recommendation:** {rec['recommendation']}")
                    st.write(f"**Details:** {rec['details']}")
    
    def _display_provision_report(self, report):
        """Display tax provision report"""
        
        st.subheader("Tax Provision Summary")
        
        # Provision summary
        summary = report['provision_summary']
        
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("Pre-tax Income", f"${summary['pretax_book_income']:,.2f}")
            st.metric("Current Tax", f"${summary['current_tax_expense']:,.2f}")
        
        with col2:
            st.metric("Deferred Tax", f"${summary['deferred_tax_expense_benefit']:,.2f}")
            st.metric("Total Provision", f"${summary['total_tax_provision']:,.2f}")
        
        with col3:
            st.metric("Effective Rate", f"{summary['effective_tax_rate']:.2f}%")
            st.metric("Statutory Rate", f"{summary['statutory_tax_rate']:.2f}%")
        
        # Visualizations
        if 'visualizations' in report:
            st.subheader("📊 Provision Analysis")
            for viz_name, viz_html in report['visualizations'].items():
                st.components.v1.html(viz_html, height=400)
    
    def _display_trend_analysis(self, trend_analysis):
        """Display trend analysis results"""
        
        st.subheader("📈 Trend Analysis Results")
        
        # Net position trend chart
        if trend_analysis['net_position_trend']:
            trend_df = pd.DataFrame(trend_analysis['net_position_trend'])
            
            fig = px.line(
                trend_df,
                x='period',
                y='net_position',
                title="Net Deferred Tax Position Trend",
                labels={'net_position': 'Net Position ($)', 'period': 'Period'}
            )
            st.plotly_chart(fig, use_container_width=True)
        
        # Key insights
        if trend_analysis['key_insights']:
            st.subheader("🔍 Key Insights")
            for insight in trend_analysis['key_insights']:
                st.info(insight)
        
        # Period-over-period changes
        if trend_analysis['changes_by_period']:
            st.subheader("📊 Period-over-Period Changes")
            changes_df = pd.DataFrame(trend_analysis['changes_by_period']).T
            st.dataframe(changes_df, use_container_width=True)
    
    def show_provision_page(self, company_id, period_id):
        st.header("📊 Provision Analysis")
        
        # Current provision overview
        try:
            conn = self.db.get_connection()
            provision_query = """
                SELECT * FROM tax_provision 
                WHERE company_id = ? AND period_id = ?
            """
            provision_df = pd.read_sql_query(provision_query, conn, params=[company_id, period_id])
            conn.close()
            
            if not provision_df.empty:
                provision_data = provision_df.iloc[0]
                
                st.subheader("Current Period Provision")
                
                col1, col2, col3 = st.columns(3)
                
                with col1:
                    st.metric("Pre-tax Income", f"${provision_data['pretax_book_income']:,.2f}")
                    st.metric("Taxable Income", f"${provision_data['taxable_income']:,.2f}")
                
                with col2:
                    st.metric("Current Tax", f"${provision_data['current_tax_expense']:,.2f}")
                    st.metric("Deferred Tax", f"${provision_data['deferred_tax_expense_benefit']:,.2f}")
                
                with col3:
                    st.metric("Total Provision", f"${provision_data['total_tax_provision']:,.2f}")
                    st.metric("Effective Rate", f"{provision_data['effective_tax_rate']:.2f}%")
                
                # Rate reconciliation analysis
                st.subheader("Rate Reconciliation")
                
                effective_rate = provision_data['effective_tax_rate']
                statutory_rate = provision_data['statutory_tax_rate']
                rate_difference = effective_rate - statutory_rate
                
                if abs(rate_difference) > 0.1:
                    if rate_difference > 0:
                        st.warning(f"Effective rate exceeds statutory rate by {rate_difference:.2f} percentage points")
                    else:
                        st.info(f"Effective rate is below statutory rate by {abs(rate_difference):.2f} percentage points")
                else:
                    st.success("Effective rate is close to statutory rate")
            
            else:
                st.info("No tax provision data available for this period")
        
        except Exception as e:
            st.error(f"Error loading provision data: {str(e)}")
    
    def show_planning_page(self, company_id, period_id):
        st.header("🎯 Tax Planning Tools")
        
        # Tax planning recommendations
        st.subheader("Tax Planning Recommendations")
        
        if st.button("Generate Planning Recommendations", type="primary"):
            try:
                with st.spinner("Generating tax planning recommendations..."):
                    recommendations = self.analyzer.generate_tax_planning_recommendations(company_id, period_id)
                
                if recommendations:
                    st.success(f"Generated {len(recommendations)} recommendations!")
                    
                    for i, rec in enumerate(recommendations, 1):
                        with st.expander(f"Recommendation {i}: {rec['category']} ({rec['priority']} Priority)"):
                            st.write(f"**Recommendation:** {rec['recommendation']}")
                            st.write(f"**Expected Impact:** {rec['impact']}")
                            st.write(f"**Timeline:** {rec['implementation_timeline']}")
                else:
                    st.info("No specific planning recommendations available at this time")
                    
            except Exception as e:
                st.error(f"Error generating recommendations: {str(e)}")
        
        # Scenario analysis tool
        st.subheader("Scenario Analysis")
        
        st.write("Analyze the impact of different scenarios on deferred tax positions:")
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.write("**Tax Rate Change Scenario**")
            current_rate = st.number_input("Current Tax Rate (%)", value=21.0, min_value=0.0, max_value=50.0, step=0.1)
            new_rate = st.number_input("New Tax Rate (%)", value=25.0, min_value=0.0, max_value=50.0, step=0.1)
        
        with col2:
            st.write("**Timing Scenario**")
            acceleration_factor = st.slider("Reversal Acceleration Factor", 0.5, 2.0, 1.0, 0.1)
            st.write(f"Reversals will occur {acceleration_factor:.1f}x faster/slower than projected")
        
        if st.button("Run Scenario Analysis"):
            try:
                # Get current deferred tax positions
                deferred_calc = self.calculator.calculate_deferred_taxes(company_id, period_id)
                
                # Calculate rate change impact
                rate_change_impact = (new_rate - current_rate) / 100 * sum(
                    calc['difference_amount'] for calc in deferred_calc['calculations']
                )
                
                st.subheader("Scenario Results")
                
                col1, col2 = st.columns(2)
                
                with col1:
                    st.write("**Tax Rate Change Impact**")
                    if rate_change_impact > 0:
                        st.success(f"Additional DTA/DTL: ${rate_change_impact:,.2f}")
                    elif rate_change_impact < 0:
                        st.info(f"Reduced DTA/DTL: ${abs(rate_change_impact):,.2f}")
                    else:
                        st.info("No impact from rate change")
                
                with col2:
                    st.write("**Timing Impact Analysis**")
                    if acceleration_factor > 1:
                        st.warning("Faster reversals may require more current period planning")
                    elif acceleration_factor < 1:
                        st.info("Slower reversals extend planning horizon")
                    else:
                        st.success("No change to reversal timing")
                        
            except Exception as e:
                st.error(f"Error in scenario analysis: {str(e)}")
        
        # Export functionality
        st.subheader("📥 Export Data")
        
        export_format = st.selectbox("Export Format", ["Excel", "CSV", "JSON"])
        
        if st.button("Export Current Analysis"):
            try:
                # Generate comprehensive report
                report = self.reporter.generate_deferred_tax_summary_report(company_id, period_id)
                
                if export_format == "Excel":
                    filename = f"deferred_tax_report_{period_id}.xlsx"
                    success = self.reporter.export_to_excel(report, filename)
                    if success:
                        st.success(f"Report exported to {filename}")
                        
                        # Provide download link
                        with open(filename, "rb") as file:
                            st.download_button(
                                label="Download Excel File",
                                data=file.read(),
                                file_name=filename,
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                            )
                    else:
                        st.error("Failed to export to Excel")
                
                elif export_format == "CSV":
                    csv_data = self.reporter.export_to_csv(report)
                    st.download_button(
                        label="Download CSV",
                        data=csv_data,
                        file_name=f"deferred_tax_data_{period_id}.csv",
                        mime="text/csv"
                    )
                
                elif export_format == "JSON":
                    json_data = json.dumps(report, indent=2, default=str)
                    st.download_button(
                        label="Download JSON",
                        data=json_data,
                        file_name=f"deferred_tax_report_{period_id}.json",
                        mime="application/json"
                    )
                    
            except Exception as e:
                st.error(f"Error exporting data: {str(e)}")

def main():
    dashboard = DeferredTaxDashboard()
    dashboard.run()

if __name__ == "__main__":
    main()