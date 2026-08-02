import React, { useRef } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Upload, User, Briefcase, GraduationCap, Star } from 'lucide-react'
import toast from 'react-hot-toast'
import { AppShell, PageHeader } from '../../components/shared/Layout'
import { Spinner, EmptyState } from '../../components/shared/UI'
import { careerApi } from '../../lib/api'

export const ProfilePage: React.FC = () => {
  const fileRef = useRef<HTMLInputElement>(null)
  const queryClient = useQueryClient()

  const { data: profile, isLoading } = useQuery({
    queryKey: ['profile'],
    queryFn: () => careerApi.getProfile().then(r => r.data),
    retry: false,
  })

  const uploadMutation = useMutation({
    mutationFn: (file: File) => careerApi.uploadResume(file),
    onSuccess: () => {
      toast.success('Resume uploaded! Parsing in progress...')
      queryClient.invalidateQueries({ queryKey: ['profile'] })
    },
    onError: () => toast.error('Upload failed. Please try a PDF or DOCX under 5MB.'),
  })

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) uploadMutation.mutate(file)
  }

  return (
    <AppShell>
      <PageHeader
        title="My Profile"
        subtitle="Your resume and parsed profile used for matching"
        actions={
          <>
            <input
              ref={fileRef}
              type="file"
              accept=".pdf,.docx"
              className="hidden"
              onChange={handleFileChange}
            />
            <button
              onClick={() => fileRef.current?.click()}
              disabled={uploadMutation.isPending}
              className="btn-primary flex items-center gap-2"
            >
              {uploadMutation.isPending
                ? <Spinner size={14} className="text-white" />
                : <Upload size={14} />
              }
              {profile ? 'Update resume' : 'Upload resume'}
            </button>
          </>
        }
      />

      {isLoading ? (
        <div className="flex justify-center py-20"><Spinner size={32} /></div>
      ) : !profile ? (
        <div className="card p-12">
          <EmptyState
            icon={<Upload size={40} />}
            title="No resume uploaded yet"
            description="Upload your resume (PDF or DOCX) to start matching. Your data is encrypted and stored securely under DPDP 2023."
            action={
              <button
                onClick={() => fileRef.current?.click()}
                className="btn-primary"
              >
                Upload resume
              </button>
            }
          />
        </div>
      ) : (
        <div className="grid grid-cols-3 gap-6">

          {/* Summary card */}
          <div className="card p-6 col-span-1">
            <div className="flex items-center gap-3 mb-4">
              <div className="w-12 h-12 rounded-full bg-brand-100 flex items-center justify-center">
                <User size={22} className="text-brand-600" />
              </div>
              <div>
                <p className="font-semibold text-gray-900">{profile.current_title || 'Professional'}</p>
                <p className="text-sm text-gray-500">{profile.current_company || '—'}</p>
              </div>
            </div>

            <div className="space-y-3 text-sm">
              <div className="flex justify-between">
                <span className="text-gray-500">Experience</span>
                <span className="font-medium">{profile.total_experience_years || 0} yrs</span>
              </div>
              <div className="flex justify-between">
                <span className="text-gray-500">Premier institute</span>
                <span className={profile.has_premier_institute ? 'badge-green' : 'badge-gray'}>
                  {profile.has_premier_institute ? 'Yes' : 'No'}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-gray-500">Resume parsed</span>
                <span className="font-medium text-green-600">
                  {profile.resume_parsed_at
                    ? new Date(profile.resume_parsed_at).toLocaleDateString('en-IN')
                    : '—'}
                </span>
              </div>
            </div>
          </div>

          {/* Skills */}
          <div className="card p-6 col-span-2">
            <div className="flex items-center gap-2 mb-4">
              <Star size={16} className="text-brand-600" />
              <h2 className="text-base font-semibold text-gray-900">Skills detected</h2>
            </div>
            {profile.skills?.length ? (
              <div className="flex flex-wrap gap-2">
                {profile.skills.map((skill: string) => (
                  <span key={skill} className="badge-blue">{skill}</span>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-400">Skills will appear after resume parsing completes.</p>
            )}
          </div>

          {/* Education */}
          {profile.education?.length > 0 && (
            <div className="card p-6 col-span-3">
              <div className="flex items-center gap-2 mb-4">
                <GraduationCap size={16} className="text-brand-600" />
                <h2 className="text-base font-semibold text-gray-900">Education</h2>
              </div>
              <div className="grid grid-cols-3 gap-4">
                {profile.education.map((edu: any, i: number) => (
                  <div key={i} className="p-4 rounded-lg bg-gray-50 border border-gray-100">
                    <p className="font-medium text-gray-900 text-sm">{edu.institute}</p>
                    <p className="text-xs text-gray-500 mt-0.5">{edu.degree} · {edu.field}</p>
                    <p className="text-xs text-gray-400 mt-1">
                      {edu.year} {edu.cgpa ? `· CGPA ${edu.cgpa}` : ''} {edu.percentage ? `· ${edu.percentage}%` : ''}
                    </p>
                    {edu.is_premier && (
                      <span className="badge-green mt-2 inline-block">Premier</span>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Certifications */}
          {profile.certifications?.length > 0 && (
            <div className="card p-6 col-span-3">
              <div className="flex items-center gap-2 mb-4">
                <Briefcase size={16} className="text-brand-600" />
                <h2 className="text-base font-semibold text-gray-900">Certifications</h2>
              </div>
              <div className="flex flex-wrap gap-2">
                {profile.certifications.map((cert: string) => (
                  <span key={cert} className="badge-purple">{cert}</span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </AppShell>
  )
}
